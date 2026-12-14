"""One historical BTC monthly TPO target per NY calendar month. No fills.

The decision uses the immediately preceding complete New York calendar month
and the next month's first open. Only path labels inspect the observation
month's high and low. TPO and path semantics are shared with the frozen weekly
study; bootstrap units are calendar-quarter clusters of monthly observations.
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

EXPERIMENT = Path("experiments/active/exp-btc-month-tpo-magnet-20261215-v1")
CONFIG = EXPERIMENT / "config.json"


def calendar(ts, cfg):
    """Yield complete NY calendar-month observations and their prior profiles."""
    zone = cfg["timezone"]
    start, cut, end = [
        pd.Timestamp(cfg[key]).tz_convert(zone) for key in ("start", "split", "end")
    ]

    def month_start(value):
        return value.normalize().replace(day=1)

    first = month_start(start) - pd.DateOffset(months=1)
    last = month_start(end) + pd.DateOffset(months=1)
    dates = pd.date_range(first, last, freq="MS")
    ms = dates.tz_convert("UTC").asi8 // 1_000_000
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


def quarter_proxy_date(value):
    """Map true month starts to ordered Mondays, three per NY calendar quarter."""
    month = pd.Timestamp(value)
    quarter = month.year * 4 + (month.month - 1) // 3
    anchor_quarter = 2021 * 4 + 3
    month_in_quarter = (month.month - 1) % 3
    proxy_week = (quarter - anchor_quarter) * 3 + month_in_quarter
    anchor = pd.Timestamp("2021-10-18")
    return (anchor + pd.Timedelta(weeks=proxy_week)).date().isoformat()


def summarize(events, controls, cfg):
    """Reuse weekly summaries with proxy Mondays for calendar-quarter grouping."""
    if cfg["bootstrap"]["weeks"] != 3:
        raise ValueError("Quarter proxy mapping requires three bootstrap weeks")
    event_copy, control_copy = events.copy(), controls.copy()
    event_copy["week"] = event_copy.week.map(quarter_proxy_date)
    control_copy["week"] = control_copy.week.map(quarter_proxy_date)
    return weekly.summarize(event_copy, control_copy, cfg)


def build(ts, prices, cfg):
    """Emit monthly POC outcomes, randomized controls and excluded windows."""
    events, controls, excluded = [], [], []
    for month, period, a, b, c, reason in calendar(ts, cfg):
        if reason:
            excluded.append({"week": month, "reason": reason})
            continue
        low, high, counts, idx, poc = weekly.profile(
            prices[a:b], cfg["rows"], cfg["minutes_per_block"]
        )
        mark = int(prices[b, 0])
        shifts = weekly.offsets(mark, poc, low, high, counts, cfg, month)
        future_high, future_low = prices[b:c, 1], prices[b:c, 2]
        mult = cfg["tick"]
        base = {"week": month, "period": period}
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
        periods[key] = summarize(event_part, control_part, cfg)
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
        "cluster_unit": cfg["bootstrap"]["unit"],
        "small_sample_note": cfg["small_sample_note"],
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
