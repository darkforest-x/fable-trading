"""Stratify frozen, fee-aware native M1-D outcomes by prior-week TPO at MSB.

Run at repo root. The only decision feature uses the prior week plus the
current prefix through the hourly MSB. Later Deep fills and random controls
come directly from the matching native run and cannot affect that feature.
"""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.evaluation.btc_weekly_tpo_magnet import digest, profile
from yoyo.research_workspace import m1_touch as parent
from yoyo.research_workspace import m1_touch_stats as stats
from yoyo.research_workspace.m1d_ote import streak

EXP = Path("experiments/active/exp-m1d-weekly-npoc-okx26-um632-20261214-v1")
CONFIG = EXP / "config.json"
CFG = json.loads(CONFIG.read_text())
STEP = parent.STEP
SCALE = 10**10
ROWS = 80
KEYS = ["symbol", "week", "split", "sweep_ms", "confirm_ms", "entry_ms"]


@lru_cache(None)
def bounds(week):
    """Two NY calendar opens, including 167- and 169-hour prior weeks."""
    start = pd.Timestamp(week, tz="America/New_York")
    if start.weekday():
        raise ValueError(week)
    return parent.ms(start - pd.DateOffset(weeks=1)), parent.ms(start)


def complete(t, start, end):
    return (
        len(t) > 0
        and t[0] == start
        and t[-1] + STEP == end
        and np.all(np.diff(t) == STEP)
    )


def previous(t, bars, prior, start, tick):
    """Return closed prior-week center in 1e-10 units or a named exclusion."""
    if not complete(t, prior, start):
        return None, "missing_prior"
    unit = round(tick * SCALE)
    if unit < 1 or len(t) % 6:
        raise ValueError("Invalid tick or partial TPO block")
    if int(bars[:, 1].max()) - int(bars[:, 2].min()) < ROWS * unit:
        return None, "narrow_prior"
    lo, hi, _, row, _ = profile(bars, ROWS, 6)
    # Round just once at the execution tick, even for historical sub-tick prices.
    center = 2 * ROWS * lo + (2 * row + 1) * (hi - lo)
    return ((center + ROWS * unit) // (2 * ROWS * unit)) * unit, None


def touched(prefix, poc):
    return bool(((prefix[:, 2] <= poc) & (poc <= prefix[:, 1])).any())


def classify(prefix, sweep_index, poc, exclusion):
    """Closed 5m OHLC from Monday through MSB only. Sweep index denotes 1h open."""
    if (
        len(prefix) % 12
        or sweep_index % 12
        or not 288 <= sweep_index <= len(prefix) - 12
    ):
        raise ValueError("Invalid Monday/sweep/MSB clock")
    high, low = int(prefix[:288, 1].max()), int(prefix[:288, 2].min())
    peak = int(prefix[sweep_index : sweep_index + 12, 1].max())
    if peak <= high:
        raise ValueError("Missing upside sweep")
    outside = streak(prefix[299:sweep_index:12, 3] > high)
    review = outside >= 2 and 1000 * (peak - low) <= 1618 * (high - low)
    close = int(prefix[-1, 3])
    if poc is None:
        state = exclusion
    elif touched(prefix, poc):
        state = "touched"
    else:
        state = "below" if poc < close else "above"
    return {
        "state": state,
        "review": review,
        "msb_close": close / SCALE,
        "poc": None if poc is None else poc / SCALE,
        "mon_high": high / SCALE,
        "mon_low": low / SCALE,
        "sweep_high": peak / SCALE,
        "prior_run": outside,
    }


def verify_anchor(w, row):
    """Swift stores the active supply edge in anchor, and Monday low in raw_target."""
    high, low, peak = row["mon_high"], row["mon_low"], row["sweep_high"]
    extension = high + 0.618 * (high - low)
    expected = extension if peak > extension else high
    if not np.allclose(
        [w.anchor, w.raw_target, w.raw_stop],
        [expected, low, peak * 1.0015],
        rtol=1e-12,
        atol=1e-13,
    ):
        raise ValueError((w.symbol, w.confirm_ms, "Parent sweep or bound drift"))


def label_symbol(job):
    venue, symbol, waves, cov = job
    t, raw = parent.load_data(venue, symbol, parent.ms(CFG["end"][venue]))
    if (
        (len(t), int(t[0]), int(t[-1]), int((np.diff(t) != STEP).sum()))
        != (cov.bars, cov.first, cov.last, cov.gaps)
        or np.any(np.diff(t) <= 0)
        or np.any(t % STEP)
    ):
        raise ValueError(f"Source clock drift for {symbol}")
    prices = np.column_stack(raw)
    if not np.isfinite(prices).all() or np.any(prices <= 0) or np.any(prices >= 1e6):
        raise ValueError(f"Invalid or out-of-scale prices for {symbol}")
    bars = np.rint(prices * SCALE).astype(np.int64)
    records = []
    cache = {}
    for w in waves.itertuples():
        prior, start = bounds(w.week)
        a, b, sw, k = t.searchsorted([prior, start, w.sweep_ms, w.confirm_ms])
        if not complete(t[b:k], start, w.confirm_ms) or t[sw] != w.sweep_ms:
            raise ValueError((symbol, w.confirm_ms, "parent prefix changed"))
        if start not in cache:
            cache[start] = previous(t[a:b], bars[a:b], prior, start, cov.tick)
        poc, exclusion = cache[start]
        row = classify(bars[b:k], sw - b, poc, exclusion)
        verify_anchor(w, row)
        row["index"] = w.Index
        # Post-decision diagnostics are never used for group assignment.
        if w.status == "fill":
            j = w.entry_i + 1
            if not (
                j > k
                and t[j - 1] + STEP == w.entry_ms
                and abs(raw[3][j - 1] - w.signal_close) < 1e-10
                and j - k == (w.entry_ms - w.confirm_ms) // STEP
            ):
                raise ValueError((symbol, w.confirm_ms, "Deep drift"))
            if row["state"] == "below":
                row["hit_by_entry"] = touched(bars[k:j], poc)
                row["between_entry_tp"] = bool(w.target < row["poc"] < w.entry)
                row["at_or_below_tp"] = bool(row["poc"] <= w.target)
        records.append(row)
    return records


def inputs(venue):
    """Reconcile full parent controls and the real-order identities before joining."""
    base = parent.OUT
    if (
        CFG["parent"] != base.name
        or any(CFG[k] != parent.CFG[k] for k in ("start", "split", "end", "seed"))
        or CFG["draws"] != 10000
    ):
        raise ValueError("Changed protocol")
    manifest = json.loads((base / "provenance.json").read_text())
    files = [base / f"{name}_{venue}.parquet" for name in ("waves", "paired", "fills")]
    files.append(base / f"coverage_{venue}.csv")
    for path in files:
        if digest(path) != manifest["results"][path.name]["sha256"]:
            raise ValueError(f"Parent ledger drift: {path}")
    waves, pairs, fills = map(pd.read_parquet, files[:3])
    check = stats.paired(fills)
    pd.testing.assert_frame_equal(check, pairs[check.columns], check_exact=True)
    w = waves[waves.kind.eq("M1-D")].copy()
    p = pairs[pairs.kind.eq("M1-D")].copy()
    if not (
        w.side.eq(-1).all()
        and p.side.eq(-1).all()
        and p.entry_ms.gt(p.confirm_ms).all()
        and not w.duplicated(["symbol", "confirm_ms"]).any()
    ):
        raise ValueError("Invalid native waves")
    coverage = {r.symbol: r for r in pd.read_csv(files[3]).itertuples()}
    return w, p, coverage


def build(venue):
    from concurrent.futures import ThreadPoolExecutor

    w, pairs, coverage = inputs(venue)
    jobs = [(venue, sym, g, coverage[sym]) for sym, g in w.groupby("symbol")]
    with ThreadPoolExecutor(max_workers=2) as pool:
        labels = pd.DataFrame(
            [row for rows in pool.map(label_symbol, jobs) for row in rows]
        ).set_index("index", verify_integrity=True)
    audit = w[KEYS + ["status"]].join(labels, validate="1:1")
    if audit.state.isna().any() or len(audit) != len(labels):
        raise ValueError("Missing label")
    real = audit[audit.status.eq("fill")].merge(
        pairs, on=KEYS, how="outer", indicator=True, validate="1:1"
    )
    if not real._merge.eq("both").all():
        raise ValueError("Unreconciled fill")
    return audit, real


def describe(waves, orders):
    """Reuse parent statistics, with explicit denominators for selected waves."""
    x = stats.metrics(orders) if len(orders) else {"n": 0}
    x.update(
        waves=len(waves),
        symbol_weeks=len(waves.drop_duplicates(["week", "symbol"])),
        status=waves.status.value_counts().to_dict(),
        states=waves.state.value_counts().to_dict(),
        net_per_wave=orders.net_r.sum() / len(waves) if len(waves) else None,
        hit_by_entry=int(orders.hit_by_entry.eq(True).sum()),
        between_entry_tp=int(orders.between_entry_tp.eq(True).sum()),
        at_or_below_tp=int(orders.at_or_below_tp.eq(True).sum()),
    )
    return {
        k: None if isinstance(v, float) and not np.isfinite(v) else v
        for k, v in x.items()
    }


def summarize(waves, fills):
    result = {}
    for split in ["IS", "OOS", "FULL"]:
        ws = waves if split == "FULL" else waves[waves.split == split]
        fs = fills if split == "FULL" else fills[fills.split == split]
        part = {
            "states": ws.state.value_counts().to_dict(),
            "waves": len(ws),
            "fills": len(fs),
        }
        for review, name in [(False, "standard"), (True, "outside_review")]:
            w, f = ws[ws.review == review], fs[fs.review == review]

            def group(t):
                known = t.state.isin(["below", "above", "touched"])
                return [
                    t[known],
                    t[t.state.eq("below")],
                    t[known & t.state.ne("below")],
                    t[~known],
                ]

            a, b = group(w), group(f)
            table = {
                k: describe(a[i], b[i])
                for i, k in enumerate(["all", "below", "other", "unknown"])
            }
            paired = b[0].dropna(subset=["control"]).copy()
            # The frozen estimator uses on_list as its generic Boolean membership.
            paired["on_list"] = paired.state.eq("below")
            table["paired_below_minus_all"] = (
                stats.contrast(paired, sorted(paired.week.unique()))
                if paired.on_list.any()
                else {}
            )
            part[name] = table
        result[split] = part
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=EXP / "results")
    out = parser.parse_args().output
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(out)
    summaries, audits = {}, {}
    for venue in CFG["end"]:
        print("Checking", venue, flush=True)
        audit, real = build(venue)
        summaries[venue] = summarize(audit, real)
        audits[venue] = audit
    contrasts = [
        s["OOS"]["standard"]["paired_below_minus_all"] for s in summaries.values()
    ]
    verdict = "inconclusive"
    if all(c.get("excess_lo", 0) > 0 for c in contrasts):
        verdict = "promising_historical_only"
    elif all(c.get("excess_hi", 0) < 0 for c in contrasts):
        verdict = "rejected"
    result = {
        "experiment_id": CFG["experiment_id"],
        "decision": verdict,
        "venues": summaries,
        "training_eligible": False,
        "production_eligible": False,
    }
    out.mkdir(parents=True, exist_ok=True)
    for venue, frame in audits.items():
        frame.to_csv(
            out / f"events_{venue}.csv.gz",
            index=False,
            compression={"method": "gzip", "mtime": 0},
        )
    (out / "summary.json").write_text(
        json.dumps(result, indent=2, allow_nan=False, default=lambda v: v.item()) + "\n"
    )
    receipt = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "generator_commit": subprocess.check_output(
            ["git", "log", "-1", "--format=%H", "--", __file__], text=True
        ).strip(),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "config_sha256": digest(CONFIG),
        "builder_sha256": digest(Path(__file__)),
        "parent_provenance_sha256": digest(parent.OUT / "provenance.json"),
        "sha256": {f.name: digest(f) for f in sorted(out.iterdir())},
    }
    (out / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(verdict)


if __name__ == "__main__":
    main()
