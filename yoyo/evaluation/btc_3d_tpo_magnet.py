"""One historical BTC three-day TPO target per fixed NY window.

The protocol and path labels match ``btc_weekly_tpo_magnet``. Windows start at
the configured New York midnight anchor, advance by three local calendar days,
and use only the preceding complete window to form the TPO profile.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.evaluation import btc_weekly_tpo_magnet as weekly

EXPERIMENT = Path("experiments/active/exp-btc-3d-tpo-magnet-20261214-v1")
CONFIG = EXPERIMENT / "config.json"


def calendar(ts, cfg):
    """Yield complete 3-local-day observation windows and adjacent profiles."""
    zone = cfg["timezone"]
    start, cut, end = [
        pd.Timestamp(cfg[key]).tz_convert(zone) for key in ("start", "split", "end")
    ]
    anchor = pd.Timestamp(cfg["anchor_local"]).tz_localize(zone)
    if (anchor.hour, anchor.minute, anchor.second, anchor.microsecond) != (0, 0, 0, 0):
        raise ValueError("anchor_local must be New York local midnight")

    step = pd.DateOffset(days=3)
    dates = [anchor - step]
    while dates[-1] + step <= end:
        dates.append(dates[-1] + step)
    ms = np.asarray([item.tz_convert("UTC").value // 1_000_000 for item in dates])
    edges = np.searchsorted(ts, ms)
    complete = np.diff(edges) == np.diff(ms) // 60_000

    for i in range(1, len(dates) - 1):
        observation_start, observation_end = dates[i], dates[i + 1]
        if observation_start < start or observation_end > end:
            continue
        reasons = []
        if not complete[i - 1]:
            reasons.append("profile_gap")
        if not complete[i]:
            reasons.append("observation_gap")
        if observation_start < cut < observation_end:
            reasons.append("split")
        yield (
            observation_start.date().isoformat(),
            "early" if observation_end <= cut else "late",
            int(edges[i - 1]),
            int(edges[i]),
            int(edges[i + 1]),
            "+".join(reasons),
        )


def build(ts, prices, cfg):
    """Emit one POC outcome and paired ordinary controls per usable window."""
    events, controls, excluded = [], [], []
    for window, period, a, b, c, reason in calendar(ts, cfg):
        if reason:
            excluded.append({"week": window, "reason": reason})
            continue
        low, high, counts, idx, poc = weekly.profile(
            prices[a:b], cfg["rows"], cfg["minutes_per_block"]
        )
        mark = int(prices[b, 0])
        shifts = weekly.offsets(mark, poc, low, high, counts, cfg, window)
        future_high, future_low = prices[b:c, 1], prices[b:c, 2]
        mult = cfg["tick"]
        base = {"week": window, "period": period}
        for shift in shifts:
            for delta in (-int(shift), int(shift)):
                target = poc + delta
                controls.append(
                    dict(
                        **base,
                        offset_ticks=delta,
                        price=round(target * mult, 1),
                        **weekly.path(future_high, future_low, mark, target),
                    )
                )
        labels = weekly.path(future_high, future_low, mark, poc)
        opposite = weekly.hit(future_high, future_low, 2 * mark - poc)
        events.append(
            dict(
                **base,
                open=round(mark * mult, 1),
                poc=round(poc * mult, 1),
                prior_low=round(low * mult, 1),
                prior_high=round(high * mult, 1),
                profile_blocks=(b - a) // cfg["minutes_per_block"],
                observation_minutes=c - b,
                row=idx,
                row_count=int(counts[idx]),
                peak_ties=int((counts == counts[idx]).sum()),
                side=int(np.sign(poc - mark)),
                mid_side=int(np.sign(low + high - 2 * mark)),
                distance_bp=10000 * abs(poc - mark) / mark,
                control_pairs=len(shifts),
                **labels,
                opposite_min=opposite,
                race=weekly.race(labels["hit_min"], opposite)
                if mark != poc
                else "at_open",
            )
        )
    return pd.DataFrame(events), pd.DataFrame(controls), excluded


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=EXPERIMENT / "results_okx_btc")
    out = parser.parse_args().output
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(f"Refusing to overwrite {out}")

    cfg = json.loads(CONFIG.read_text())
    ts, bars, source = weekly.read_minutes(cfg)
    events, controls, excluded = build(ts, bars, cfg)
    periods = {}
    for key in ("early", "late", "full"):
        event_part = events if key == "full" else events[events.period == key]
        control_part = controls if key == "full" else controls[controls.period == key]
        periods[key] = weekly.summarize(event_part, control_part, cfg)
    primaries = [periods[key]["local"] for key in ("early", "late")]
    decision = "inconclusive"
    if all(item["ci"][0] > 0 and item["nonzero_groups"] >= 10 for item in primaries):
        decision = "promising_historical_only"
    elif all(item["ci"][1] < 0 for item in primaries):
        decision = "rejected"

    out.mkdir(parents=True, exist_ok=True)
    events.to_csv(out / "events.csv", index=False)
    controls.to_csv(
        out / "controls.csv.gz", index=False, compression={"method": "gzip", "mtime": 0}
    )
    summary = {
        "experiment_id": cfg["experiment_id"],
        "decision": decision,
        "excluded": excluded,
        "source": source,
        "periods": periods,
        "sample_utc": {
            "start_inclusive": cfg["start"],
            "split": cfg["split"],
            "end_exclusive": cfg["end"],
        },
        "clock": cfg["clock"],
        "week_column_semantics": cfg["week_column_semantics"],
        "training_eligible": False,
        "production_eligible": False,
    }
    (out / "summary.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False) + "\n"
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
                str(Path(__file__).resolve()),
                str(CONFIG),
            ],
            text=True,
        ).strip(),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "config_sha256": digest(CONFIG),
        "builder_sha256": digest(Path(__file__)),
        "sha256": {
            name: digest(out / name)
            for name in ("summary.json", "events.csv", "controls.csv.gz")
        },
    }
    (out / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(decision, {key: periods[key]["local"] for key in periods})


if __name__ == "__main__":
    main()
