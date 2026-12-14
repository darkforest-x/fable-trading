"""S2 attribution from fixed native fills, frozen controls and original 1h data.

Clock zero is the candle carrying the sweep extreme. A three-candle gap first
exists at the close of its third candle. No outcome participates in labeling.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.research_workspace.playbook_s1b_s2 import BASE, D, H
from yoyo.research_workspace.playbook_s1b_s2 import OUT as PARENT
from yoyo.research_workspace.playbook_s1b_s2_stats import intervals, paired, stats

ROOT = BASE.parents[1]
OUT = BASE / "exp-playbook-s2-fvg-time-632-20261214-v1"
CONFIG = json.loads((OUT / "config.json").read_text())
ENGINE = (
    ROOT
    / "yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Core/PlaybookModelV3Engine.swift"
)
NATIVE = """
import Foundation
struct Candle { let time,open,high,low,close: Double }
struct PlaybookV3MotherRange {
    let high,low: Double
    var span: Double {high-low}
}
enum Check {
__METHODS__
    static func emit(_ line:String) throws {
        let v = try JSONDecoder().decode([Double].self,from: Data(line.utf8))
        let start=Int(v[1]), sweep=Int(v[2]), up=v[3]<0
        let r=PlaybookV3MotherRange(high:v[4],low:v[5])
        var b=[Candle]()
        for i in stride(from:6,to:v.count,by:5) {
            b.append(Candle(time:v[i],open:v[i+1],high:v[i+2],low:v[i+3],close:v[i+4]))
        }
        let fn = up ? hasBullishFVG : hasBearishFVG
        let zone = findVisualPreSweepFVG(bars:b,step:3600,isBullish:up,from:start,to:sweep,range:r)
        let hits=(start...sweep).filter {fn(b,3600,$0,$0)}
        let first=hits.first.map{$0+1-sweep} ?? -99
        let vis=zone.flatMap {z in b.firstIndex(where:{$0.time==z.startTime})}.map{$0+2-sweep} ?? -99
        print(Int(v[0]),first,hits.contains(sweep-1) ? 1:0,hits.contains(sweep) ? 1:0,vis,separator:",")
    }
}
while let line=readLine() {try Check.emit(line)}
"""


def swift_methods():
    """Compile the app's three exact functions with their read-only input fields."""
    text = ENGINE.read_text()
    result = []
    for name in ["hasBullishFVG", "hasBearishFVG", "findVisualPreSweepFVG"]:
        start = text.index("    private static func " + name + "(")
        result.append(text[start : text.index("\n    }", start) + 6])
    return NATIVE.replace("__METHODS__", "\n".join(result))


def timing(offset):
    if pd.isna(offset):
        return "none"
    if offset > 1:
        raise ValueError("Gap outside the frozen sweep window")
    return "before" if offset < 0 else "on" if offset == 0 else "next"


def active_at(ts, high, low, clocks, mondays):
    """Count names with a closed 1H at t and a usable NY Monday known by t.

    Match each week's 20+ Monday bars and 0.5% span qualification, without using
    any later weekly outcome, eventual listing duration or final breadth count.
    """
    if len(ts) == 0:
        return np.zeros(len(clocks), bool)
    a, b = ts.searchsorted(mondays), ts.searchsorted(mondays + 24 * H)
    ok = np.zeros(len(mondays), bool)
    for j in np.flatnonzero(b - a >= 20):
        lower = low[a[j] : b[j]].min()
        ok[j] = lower > 0 and high[a[j] : b[j]].max() / lower - 1 >= 0.005
    w = (mondays + 24 * H).searchsorted(clocks, side="right") - 1
    i = ts.searchsorted(clocks - H)
    return (
        (w >= 0)
        & ok[w]
        & (i < len(ts))
        & (ts[np.minimum(i, len(ts) - 1)] == clocks - H)
    )


def inputs(p):
    """Supply only bars through each call's MSB; window needs at most sweep+1."""
    clocks = np.sort(p.confirm_close_ms.unique())
    mondays = np.sort(p.mon_start.unique())
    counts = np.zeros(len(clocks), int)
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        src = folder / "main.swift"
        src.write_text(swift_methods())
        exe = folder / "audit"
        subprocess.run(["swiftc", "-O", src, "-o", exe], check=True)
        with (folder / "bars").open("w") as file:
            for sym, g in p.groupby("symbol"):
                with np.load(D / "data_1h" / (sym + ".npz")) as z:
                    ts, op, h, l, c = (
                        z[col] for col in ("ts", "open", "high", "low", "close")
                    )
                counts += active_at(ts, h, l, clocks, mondays)
                bars = np.column_stack([ts / 1000, op, h, l, c])
                for r in g.itertuples():
                    m, lock, sw = ts.searchsorted(
                        [r.mon_start, r.mon_start + 24 * H, r.sweep_open_ms]
                    )
                    if ts[sw] != r.sweep_open_ms or ts[sw + 1] + H > r.confirm_close_ms:
                        raise ValueError("Incomplete or post-decision FVG")
                    start = max(m, 2, sw - 6)
                    base = max(0, start - 14)
                    fields = [
                        int(r.Index),
                        int(start - base),
                        int(sw - base),
                        r.side,
                        float(h[m:lock].max()),
                        float(l[m:lock].min()),
                    ]
                    print(
                        json.dumps(fields + bars[base : sw + 2].ravel().tolist()),
                        file=file,
                    )
        with (folder / "bars").open() as file, (folder / "result").open("w") as sink:
            subprocess.run([exe], stdin=file, stdout=sink, check=True)
        result = pd.read_csv(
            folder / "result",
            names=["id", "raw_first", "has_on", "has_next", "visual_end"],
        ).set_index("id")
    if (
        not result.index.is_unique
        or set(result.index) != set(p.index)
        or not (counts > 0).all()
    ):
        raise ValueError("Coverage failure")
    p = p.join(result)
    p["active_names"] = p.confirm_close_ms.map(dict(zip(clocks, counts)))
    p["breadth_pct"] = 100 * p.causal_week_breadth / p.active_names
    p["raw_agrees"] = p.raw_first == p.fvg_end_offset.fillna(-99)
    p["visual"] = p.visual_end.ne(-99)
    p["timing"] = p.fvg_end_offset.map(timing)
    return p


def concentration(g):
    """Hold every observation fixed. Equal-weight week or same-side MSB cohort."""
    q = g.dropna(subset=["ctrl"])
    week = q.groupby("week_key")[["net_r", "ctrl"]].mean()
    pulse = q.groupby(["confirm_close_ms", "side"])[["net_r", "ctrl"]].mean()
    by_coin = g.groupby("symbol").net_r.sum()
    return {
        "coins": len(by_coin),
        "largest_coin": by_coin.idxmax(),
        "top_coin_R": by_coin.max(),
        "pulses": len(pulse),
        "weekly_net": week.net_r.mean(),
        "weekly_control": week.ctrl.mean(),
        "pulse_net": pulse.net_r.mean(),
        "pulse_control": pulse.ctrl.mean(),
        "positive_weeks": (week.net_r > 0).sum(),
        "median_week": week.net_r.median(),
    }


def analyze(p, orders, native):
    """Fixed main partitions and robustness checks use the same filtered rows."""
    both = p[p.causal_week_breadth.between(5, 14)]
    cohort = orders[orders.causal_week_breadth.between(5, 14)]
    pos = cohort[cohort.timing != "none"]
    late = pos[pos.timing != "before"]
    if len(late[late.split == "OOS"]) != 72 or len(pos[pos.split == "OOS"]) != 224:
        raise ValueError("Wrong parent")
    groups = []
    contrasts = []
    for split, g in cohort.groupby("split"):
        for key, part in g.groupby("timing"):
            denom = both[(both.split == split) & (both.timing == key)]
            groups.append(
                dict(
                    split=split,
                    scope="primary",
                    candidates=len(denom),
                    net_per_candidate=part.net_r.sum() / len(denom),
                    **stats(key, part),
                    **concentration(part),
                )
            )
        for key in ["on", "next"]:
            x, y = g[g.timing == key], g[g.timing == "before"]
            contrasts.append(
                dict(
                    split=split,
                    contrast=key + "-before",
                    n=len(x),
                    base=len(y),
                    **intervals(x, y),
                )
            )

    def check(scope, name, frame):
        for split, part in frame.groupby("split"):
            groups.append(
                dict(
                    split=split, scope=scope, **stats(name, part), **concentration(part)
                )
            )

    check("reference", "late", late)
    check("reference", "combined", pos)
    for label, condition in [
        ("exact_wave", late.wave == "exact"),
        ("other_wave", late.wave != "exact"),
        ("drawn", late.visual),
        ("not_drawn", ~late.visual),
        ("outside_two_prior_weeks", ~late.week_key.isin(CONFIG["frozen_prior_weeks"])),
        ("long", late.side == 1),
        ("short", late.side == -1),
    ]:
        check("late", label, late[condition])
    for label, comb in pos.groupby("timing"):
        check("exact", label, comb[comb.wave == "exact"])
        check(
            "other_breadth",
            label,
            orders[
                (orders.timing == label) & ~orders.causal_week_breadth.between(5, 14)
            ],
        )
        check(
            "outside_prior_weeks",
            label,
            comb[~comb.week_key.isin(CONFIG["frozen_prior_weeks"])],
        )
    # The parent S1-B ledger is short-only and stores no side column.
    if not ((native.stop > native.entry) & (native.entry > native.target)).all():
        raise ValueError("Parent S1-B direction changed")
    for source, g in native.assign(side=-1).groupby("msb_source"):
        check("S1B_pivot_source", source, g)
    weekly = (
        late.groupby(["split", "week_key", "side"])
        .agg(
            trades=("symbol", "size"),
            symbols=("symbol", "nunique"),
            net=("net_r", "sum"),
            control=("ctrl", "sum"),
            paired=("ctrl", "count"),
            excess=("excess", "sum"),
        )
        .reset_index()
    )
    yearly = (
        pos.assign(year=pos.week_key.str[:4])
        .groupby(["year", "split", "timing"])
        .agg(
            n=("net_r", "size"),
            weeks=("week_key", "nunique"),
            mean_r=("net_r", "mean"),
            ctrl=("ctrl", "mean"),
            excess=("excess", "mean"),
            net_sum=("net_r", "sum"),
            names=("active_names", "median"),
            median_share_pct=("breadth_pct", "median"),
        )
        .reset_index()
    )
    for name, table in [
        ("groups", pd.DataFrame(groups)),
        ("timing_deltas", pd.DataFrame(contrasts)),
        ("yearly", yearly),
        ("late_weeks", weekly),
    ]:
        table.to_csv(OUT / (name + "_632.csv"), index=False, float_format="%.8f")
    data = late[late.split == "OOS"].copy()
    for col in ["sweep_open_ms", "confirm_close_ms", "entry_ms", "exit_ms"]:
        data[col[:-3] + "_utc8"] = pd.to_datetime(
            data[col], unit="ms", utc=True
        ).dt.tz_convert("Asia/Shanghai")
    data.sort_values("entry_ms")[
        [
            "symbol",
            "week_key",
            "side",
            "v3_kind",
            "wave",
            "timing",
            "visual",
            "visual_end",
            "has_on",
            "has_next",
            "sweep_open_utc8",
            "confirm_close_utc8",
            "entry_utc8",
            "exit_utc8",
            "causal_week_breadth",
            "active_names",
            "breadth_pct",
            "entry",
            "stop",
            "opp_target",
            "gross_r",
            "fee_r",
            "net_r",
            "ctrl",
            "excess",
            "book_pnl",
            "fund_r",
            "sig_key",
        ]
    ].to_csv(OUT / "later_72_632.csv", index=False, float_format="%.10g")
    return {
        "signals": len(p),
        "frozen_fills": len(orders),
        "in_band_orders": len(pos),
        "raw_timing_disagreements": int((~p.raw_agrees).sum()),
        "late_disagreements": int((~data.raw_agrees).sum()),
        "later_late": len(data),
        "later_drawn": int(data.visual.sum()),
        "later_exact": int(data.wave.eq("exact").sum()),
        "late_both": int((data.has_on.eq(1) & data.has_next.eq(1)).sum()),
        "later_early_with_overlap": int(
            (
                (pos.split == "OOS")
                & (pos.timing == "before")
                & ((pos.has_on == 1) | (pos.has_next == 1))
            ).sum()
        ),
        "training_eligible": False,
        "production_eligible": False,
    }


def run():
    manifest = json.loads((PARENT / "provenance.json").read_text())
    check = [
        PARENT / name
        for name in (
            "unified_632.parquet",
            "orders_632.parquet",
            "matched_632.parquet",
            "s1b_paired_632.csv",
        )
    ] + [ENGINE]
    for path in check:
        if (
            manifest["sha256"][str(path.relative_to(ROOT))]
            != hashlib.sha256(path.read_bytes()).hexdigest()
        ):
            raise ValueError(str(path))
    p = inputs(pd.read_parquet(check[0]))
    p.to_parquet(OUT / "signal_clocks_632.parquet", index=False)
    a = pd.read_parquet(check[1])
    a["fund_r"] = a.real_funding_cost_bp / 10000 * a.entry / a.risk
    merged = paired(a[a.track != 3], pd.read_parquet(check[2]))
    detail = p[
        [
            "sig_key",
            "wave",
            "timing",
            "raw_first",
            "has_on",
            "has_next",
            "visual_end",
            "visual",
            "raw_agrees",
            "active_names",
            "breadth_pct",
        ]
    ]
    o = merged[merged.track == 2].merge(
        detail, on="sig_key", validate="1:1", how="left"
    )
    assert o.timing.notna().all() and (o.confirm_close_ms <= o.entry_ms).all()
    o.to_parquet(OUT / "fixed_orders_632.parquet", index=False)
    summary = analyze(p, o, pd.read_csv(check[3]))
    summary["command"] = (
        ".venv/bin/python -m yoyo.research_workspace.playbook_s2_timing"
    )
    summary["source_commit"] = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], text=True
    ).strip()
    summary["sha256"] = {
        str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in [*check, OUT / "config.json", *sorted(OUT.glob("*_632.*"))]
    }
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    run()
