"""One-factor M1-D screens on native fills, without changing any order.

Use prior-week TPO or the MSB-hour prefix plus the 15m confirmation bar.
All outcomes are joined after labeling. Separate configs and ledgers keep
the two filters marginal. Both reuse the original matched timing draws.
"""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.evaluation import m1d_weekly_npoc as prev
from yoyo.evaluation.btc_weekly_tpo_magnet import digest, profile
from yoyo.research_workspace import m1_touch as source
from yoyo.research_workspace.m1_touch_stats import metrics

BASE = Path("experiments/active")
EXPS = [
    BASE / ("exp-m1d-" + name + "-okx26-um632-20261215-v1")
    for name in ["value-reject", "fvg-retest"]
]
S = prev.SCALE
STEP = source.STEP


def area(counts, row):
    """Expand one adjacent TPO row at a time until at least 70% is covered."""
    lo = hi = row
    total = int(sum(counts))
    covered = int(counts[row])
    while covered * 10 < 7 * total:
        left = counts[lo - 1] if lo else -1
        right = counts[hi + 1] if hi + 1 < len(counts) else -1
        if right >= left:
            hi += 1
            covered += int(right)
        else:
            lo -= 1
            covered += int(left)
    return lo, hi


def rejected(bars, sweep_low, sweep_high, msb_close):
    """Prior week only. Compare exact integer edge numerators at MSB close."""
    low, high, counts, row, _ = profile(bars, 80, 6)
    first, last = area(counts, row)
    val = 80 * low + first * (high - low)
    vah = 80 * low + (last + 1) * (high - low)

    def reject(edge):
        return (
            80 * int(sweep_low) <= edge < 80 * int(sweep_high)
            and 80 * int(msb_close) < edge
        )

    top, bottom = reject(vah), reject(val)
    category = (
        "both" if top and bottom else "VAH" if top else "VAL" if bottom else "none"
    )
    return {
        "selected": top or bottom,
        "category": category,
        "vah": vah / (80 * S),
        "val": val / (80 * S),
    }


def retest(leg, deep):
    """5m bars from hour before sweep through MSB, and closed 15m Deep bar."""
    if len(leg) % 12 or len(deep) != 3 or len(leg) < 24:
        raise ValueError("Incomplete gap or confirmation clock")
    high = leg[:, 1].reshape(-1, 12).max(1)
    low = leg[:, 2].reshape(-1, 12).min(1)
    ceiling, floor = low[:-2], high[2:]
    gaps = ceiling > floor
    overlaps = gaps & (deep[:, 1].max() >= floor) & (deep[:, 2].min() <= ceiling)
    return {
        "selected": bool(overlaps.any()),
        "category": "overlap" if overlaps.any() else "away" if gaps.any() else "no_gap",
        "gaps": int(gaps.sum()),
        "intersections": int(overlaps.sum()),
    }


def standard(venue):
    """Read only frozen fills excluding the prior outside-consolidation flag."""
    base = prev.EXP / "results"
    receipt = json.loads((base / "receipt.json").read_text())
    events = base / f"events_{venue}.csv.gz"
    if (
        digest(events) != receipt["sha256"][events.name]
        or digest(source.OUT / "provenance.json") != receipt["parent_provenance_sha256"]
    ):
        raise ValueError("Changed labels or controls")
    e = pd.read_csv(events, float_precision="round_trip")
    _, p, cov = prev.inputs(venue)
    z = e[e.status.eq("fill")].merge(
        p, on=prev.KEYS, how="outer", validate="1:1", indicator=True
    )
    if not z._merge.eq("both").all():
        raise ValueError("Unjoined order")
    return z[~z.review].copy(), cov


def features(job):
    venue, symbol, g, cov = job
    t, raw = source.load_data(venue, symbol, source.ms(source.CFG["end"][venue]))
    if (len(t), t[0], t[-1], (np.diff(t) != STEP).sum()) != (
        cov.bars,
        cov.first,
        cov.last,
        cov.gaps,
    ):
        raise ValueError((symbol, "clock drift"))
    bars = np.rint(np.column_stack(raw) * S).astype(np.int64)
    records = []
    for e in g.itertuples():
        prior, start = prev.bounds(e.week)
        a, b, h, k, j = t.searchsorted(
            [prior, start, e.sweep_ms, e.confirm_ms, e.entry_ms]
        )
        if not (
            prev.complete(t[b:j], start, e.entry_ms)
            and t[h] == e.sweep_ms
            and k < j
            and t[k - 1] + STEP == e.confirm_ms
            and bars[k - 1, 3] == round(e.msb_close * S)
        ):
            raise ValueError((symbol, "prefix"))
        price, why = prev.previous(t[a:b], bars[a:b], prior, start, cov.tick)
        if why:
            assert e.state == why
            va = {"selected": None, "category": why, "val": None, "vah": None}
        else:
            assert price == round(e.poc * S)
            va = rejected(
                bars[a:b],
                bars[h : h + 12, 2].min(),
                bars[h : h + 12, 1].max(),
                bars[k - 1, 3],
            )
        fv = retest(bars[h - 12 : k], bars[j - 3 : j])
        records.append((e.trade_id, va, fv))
    return records


def joint(g, cfg):
    """Resample NY signal weeks jointly for nested selected versus all means."""
    x = g.dropna(subset=["control"]).copy()
    if not len(x) or not x.selected.any() or x.selected.all() or x.week.nunique() < 2:
        return {}
    data = x[["net_r", "excess"]].copy()
    for key in ["net_r", "excess"]:
        data[key + "_sel"] = data[key].where(x.selected)
    agg = data.groupby(x.week).agg(["sum", "count"])
    n = len(agg)
    weights = np.random.default_rng(cfg["seed"]).multinomial(
        n, np.full(n, 1 / n), size=cfg["draws"]
    )
    report = {}
    for field in ["net_r", "excess"]:
        mat = agg[[field + "_sel", field]].to_numpy()

        def diff(a):
            with np.errstate(divide="ignore", invalid="ignore"):
                return a[:, 0] / a[:, 1] - a[:, 2] / a[:, 3]

        draws = diff(np.einsum("ij,jk->ik", weights, mat, optimize=False))
        valid = draws[np.isfinite(draws)]
        report[field] = {
            "delta": diff(mat.sum(0, keepdims=True))[0],
            "ci": np.percentile(valid, [2.5, 97.5]).tolist(),
            "valid": len(valid),
            "weeks": n,
            "selected_weeks": int((mat[:, 1] > 0).sum()),
        }
    return report


def summarize(g, cfg):
    def cell(z):
        if not len(z):
            return {"n": 0}
        return {k: None if pd.isna(v) else v for k, v in metrics(z).items()}

    summary = {}
    for seg in ("IS", "OOS", "FULL"):
        part = g if seg == "FULL" else g[g.split.eq(seg)]
        known = part[part.selected.notna()].copy()
        known["selected"] = known.selected.astype(bool)
        summary[seg] = {
            "population": len(part),
            "unknown": len(part) - len(known),
            "all": cell(known),
            "selected": cell(known[known.selected]),
            "other": cell(known[~known.selected]),
            "groups": {name: cell(z) for name, z in part.groupby("category")},
            "contrasts": joint(known, cfg),
        }
    return summary


def save(folder, out, data, script, extra=None):
    cfg = json.loads((folder / "config.json").read_text())
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(out)
    out.mkdir(exist_ok=True, parents=True)
    totals = {}
    for venue, g in data.items():
        totals[venue] = summarize(g, cfg)
        g.to_csv(
            out / f"events_{venue}.csv.gz",
            index=False,
            compression={"method": "gzip", "mtime": 0},
        )
    tests = [s["OOS"]["contrasts"] for s in totals.values()]
    support = all(
        t and all(t[k]["ci"][0] > 0 for k in ["net_r", "excess"]) for t in tests
    )
    summary = {
        "experiment_id": folder.name,
        "venues": totals,
        "decision": "promising_historical_only" if support else "inconclusive",
        "training_eligible": False,
        "production_eligible": False,
    }
    (out / "summary.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False, default=lambda v: v.item())
        + "\n"
    )
    receipt = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "generator_commit": subprocess.check_output(
            [
                "git",
                "log",
                "-1",
                "--format=%H",
                "--",
                str(script),
                str(folder / "config.json"),
            ],
            text=True,
        ).strip(),
        "config_sha256": digest(folder / "config.json"),
        "builder_sha256": digest(script),
        "summary_code_sha256": digest(Path(__file__)),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "parent_sha256": digest(source.OUT / "provenance.json"),
        "labels_receipt_sha256": digest(prev.EXP / "results/receipt.json"),
        "sha256": {f.name: digest(f) for f in sorted(out.iterdir())},
    }
    if extra:
        receipt["sources"] = extra
    (out / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(folder.name, summary["decision"], flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--subdir", default="results")
    args = parser.parse_args()
    results = [{}, {}]
    for venue in source.CFG["end"]:
        g, cov = standard(venue)
        jobs = [(venue, s, z, cov[s]) for s, z in g.groupby("symbol")]
        with ThreadPoolExecutor(max_workers=2) as pool:
            records = [r for rows in pool.map(features, jobs) for r in rows]
        print(venue, len(records), flush=True)
        for i in range(2):
            labels = pd.DataFrame([{"trade_id": r[0], **r[i + 1]} for r in records])
            joined = g.merge(labels, on="trade_id", how="left", validate="1:1")
            assert joined.category.notna().all()
            results[i][venue] = joined.drop(
                columns=[
                    "_merge",
                    "on_list",
                    "first_ms",
                    "listed_at_msb",
                    "state",
                    "poc",
                    "hit_by_entry",
                    "at_or_below_tp",
                    "between_entry_tp",
                ]
            )
    for i, folder in enumerate(EXPS):
        save(folder, folder / args.subdir, results[i], Path(__file__))


if __name__ == "__main__":
    main()
