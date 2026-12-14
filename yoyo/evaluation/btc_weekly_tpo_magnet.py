"""One historical BTC weekly TPO target per NY week. No fills or positions.

The decision uses the completed preceding week plus the new week's first open.
Only path labels inspect the new week's high and low. All target prices are
integer ticks internally. The accompanying config is the frozen protocol.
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

EXPERIMENT = Path("experiments/active/exp-btc-weekly-tpo-magnet-20261214-v1")
CONFIG = EXPERIMENT / "config.json"


def read_minutes(cfg):
    """Read ts and OHLC only. Fail on duplicate, unordered or malformed bars."""
    frames, sources = [], []
    for item in cfg["inputs"]:
        path = Path(item["path"])
        size = path.stat().st_size
        if size != item["bytes"]:
            raise ValueError(f"Archive size changed: {path}")
        data = pd.read_csv(path, usecols=["ts", "open", "high", "low", "close"])
        sources.append(
            {
                "path": str(path),
                "bytes": size,
                "rows": len(data),
                "first_ms": int(data.ts.iloc[0]),
                "last_ms": int(data.ts.iloc[-1]),
            }
        )
        frames.append(data)
    bars = pd.concat(frames, ignore_index=True)
    ts = bars.ts.to_numpy()
    if ts.dtype.kind not in "iu" or (ts % 60000).any() or (np.diff(ts) <= 0).any():
        raise ValueError("Expected strictly increasing exact minute timestamps")
    raw = bars[["open", "high", "low", "close"]].to_numpy() / cfg["tick"]
    rounded = np.rint(raw)
    if not np.isfinite(raw).all() or np.abs(rounded - raw).max() > 1e-6:
        raise ValueError("Non-finite or off-grid OHLC")
    prices = rounded.astype(np.int64)
    if (
        (prices <= 0).any()
        or (prices[:, 1] != prices.max(1)).any()
        or (prices[:, 2] != prices.min(1)).any()
    ):
        raise ValueError("Invalid OHLC range")
    gaps = [
        {
            "before_ms": int(ts[i]),
            "after_ms": int(ts[i + 1]),
            "minutes": int((ts[i + 1] - ts[i]) // 60000 - 1),
        }
        for i in np.flatnonzero(np.diff(ts) != 60000)
    ]
    return ts, prices, {"inputs": sources, "gaps": gaps}


def calendar(ts, cfg):
    """Only complete observation weeks in a segment; previous week is warmup."""
    start, cut, end = [pd.Timestamp(cfg[k]) for k in ("start", "split", "end")]
    zone = cfg["timezone"]
    lo = start.tz_convert(zone).normalize() - pd.DateOffset(weeks=1)
    dates = pd.date_range(lo, end.tz_convert(zone), freq="W-MON")
    ms = dates.asi8 // 1_000_000
    edges = np.searchsorted(ts, ms)
    complete = np.diff(edges) == np.diff(ms) // 60000
    for i in range(1, len(ms) - 1):
        a, b = dates[i], dates[i + 1]
        if a < start or b > end:
            continue
        why = []
        if not complete[i - 1]:
            why.append("profile_gap")
        if not complete[i]:
            why.append("observation_gap")
        if a < cut < b:
            why.append("split")
        yield (
            a.date().isoformat(),
            "early" if b <= cut else "late",
            int(edges[i - 1]),
            int(edges[i]),
            int(edges[i + 1]),
            "+".join(why),
        )


def row_of(price, low, high, rows):
    """Left-closed uniform rows in integer ticks. Include high in last row."""
    return np.minimum((price - low) * rows // (high - low), rows - 1)


def profile(prior, rows, block):
    """Prior complete [open,high,low,close] minutes only, one vote per block-row."""
    low, high = int(prior[:, 2].min()), int(prior[:, 1].max())
    if high - low < rows or len(prior) % block:
        raise ValueError("Cannot form full blocks or distinct rows")
    floor = row_of(prior[:, 2].reshape(-1, block).min(1), low, high, rows)
    ceiling = row_of(prior[:, 1].reshape(-1, block).max(1), low, high, rows)
    counts = (
        np.bincount(floor, minlength=rows + 1)
        - np.bincount(ceiling + 1, minlength=rows + 1)
    ).cumsum()[:rows]
    tied = np.flatnonzero(counts == counts.max())
    chosen = int(tied[np.abs(2 * tied + 1 - rows).argmin()])
    price = low + ((2 * chosen + 1) * (high - low) + rows) // (2 * rows)
    return low, high, counts, chosen, price


def offsets(mark, poc, low, high, counts, cfg, week):
    """Sample distinct symmetric ordinary levels using only frozen rows and open."""
    limit = min(
        abs(mark - poc) * cfg["distance_band_pct"] // 100, poc - low, high - poc
    )
    steps = np.arange(1, limit + 1)
    left = row_of(poc - steps, low, high, len(counts))
    right = row_of(poc + steps, low, high, len(counts))
    ordinary = (counts < counts.max()) & (counts > 0)
    choices = steps[ordinary[left] & ordinary[right]]
    rng = np.random.default_rng([cfg["seed"], int(week.replace("-", ""))])
    return rng.choice(
        choices, size=min(len(choices), cfg["control_pairs"]), replace=False
    )


def hit(high, low, target):
    """First minute covering the tick. Gaps across the tick do not count."""
    covered = (low <= target) & (high >= target)
    return int(covered.argmax()) if covered.any() else -1


def path(high, low, mark, target):
    """Future path labels only. Bound MAE without assigning a within-minute order."""
    minute = hit(high, low, target)
    side = int(np.sign(target - mark))
    adverse = mark - low if side > 0 else high - mark
    if not side:
        return {"hit_min": minute, "pre_mae_bp": 0.0, "upper_mae_bp": 0.0}
    stop = len(high) if minute < 0 else minute
    before = int(adverse[:stop].max(initial=0))
    through = max(before, int(adverse[minute])) if minute >= 0 else before
    return {
        "hit_min": minute,
        "pre_mae_bp": 10000 * before / mark,
        "upper_mae_bp": 10000 * through / mark,
    }


def race(first, other):
    if first == other:
        return "neither" if first < 0 else "ambiguous"
    return "poc" if other < 0 or 0 <= first < other else "opposite"


def build(ts, prices, cfg):
    """Emit decision metadata, target outcomes, randomized controls and exclusions."""
    events, controls, excluded = [], [], []
    for week, period, a, b, c, reason in calendar(ts, cfg):
        if reason:
            excluded.append({"week": week, "reason": reason})
            continue
        lo, hi, counts, idx, poc = profile(
            prices[a:b], cfg["rows"], cfg["minutes_per_block"]
        )
        mark = int(prices[b, 0])
        shifts = offsets(mark, poc, lo, hi, counts, cfg, week)
        high, low = prices[b:c, 1], prices[b:c, 2]
        mult = cfg["tick"]
        base = {"week": week, "period": period}
        for shift in shifts:
            for delta in (-int(shift), int(shift)):
                target = poc + delta
                controls.append(
                    dict(
                        **base,
                        offset_ticks=delta,
                        price=round(target * mult, 1),
                        **path(high, low, mark, target),
                    )
                )
        labels = path(high, low, mark, poc)
        other = hit(high, low, 2 * mark - poc)
        events.append(
            dict(
                **base,
                open=round(mark * mult, 1),
                poc=round(poc * mult, 1),
                prior_low=round(lo * mult, 1),
                prior_high=round(hi * mult, 1),
                profile_blocks=(b - a) // cfg["minutes_per_block"],
                observation_minutes=c - b,
                row=idx,
                row_count=int(counts[idx]),
                peak_ties=int((counts == counts[idx]).sum()),
                side=int(np.sign(poc - mark)),
                mid_side=int(np.sign(lo + hi - 2 * mark)),
                distance_bp=10000 * abs(poc - mark) / mark,
                control_pairs=len(shifts),
                **labels,
                opposite_min=other,
                race=race(labels["hit_min"], other) if mark != poc else "at_open",
            )
        )
    return pd.DataFrame(events), pd.DataFrame(controls), excluded


def contrast(weeks, actual, control, cfg):
    """Paired weekly means; resample independent units as four-calendar-week groups."""
    diff = np.asarray(actual, float) - np.asarray(control, float)
    if not len(diff):
        return {"n": 0}
    settings = cfg["bootstrap"]
    anchor = pd.Timestamp("2021-10-18")
    groups = (pd.to_datetime(weeks) - anchor).dt.days.to_numpy() // (
        7 * settings["weeks"]
    )
    unique, inv = np.unique(groups, return_inverse=True)
    totals = np.bincount(inv, weights=diff)
    sizes = np.bincount(inv)
    rng = np.random.default_rng(cfg["seed"])
    draws = rng.integers(len(unique), size=(settings["draws"], len(unique)))
    means = totals[draws].sum(1) / sizes[draws].sum(1)
    tail = (1 - settings["confidence"]) / 2
    ci = np.quantile(means, [tail, 1 - tail])
    center = float(diff.mean())
    p = (1 + np.count_nonzero(np.abs(means - center) >= abs(center) - 1e-12)) / (
        len(means) + 1
    )
    return {
        "n": len(diff),
        "actual": float(np.mean(actual)),
        "control": float(np.mean(control)),
        "excess": center,
        "ci": ci.tolist(),
        "centered_p": float(p) if np.ptp(means) > 1e-12 else None,
        "groups": len(unique),
        "nonzero_groups": int((np.abs(totals) > 1e-12).sum()),
        "better": int((diff > 0).sum()),
        "worse": int((diff < 0).sum()),
    }


def quantiles(values, weights=None):
    """Inverse empirical CDF; e.g. each matched week totals one control weight."""
    v = np.asarray(values)
    if not len(v):
        return {}
    w = np.ones(len(v)) if weights is None else np.asarray(weights)
    order = v.argsort()
    cdf = np.cumsum(w[order])
    return {
        f"p{q}": float(v[order[np.searchsorted(cdf, q * cdf[-1] / 100)]])
        for q in (25, 50, 75, 90)
    }


def path_summary(frame, weights=None):
    hit_mask = frame.hit_min.to_numpy() >= 0
    w = np.ones(len(frame)) if weights is None else np.asarray(weights)
    hits = frame[hit_mask]
    return {
        "hit_rate": float(np.average(hit_mask, weights=w)) if len(w) else None,
        "hit_time_minutes": quantiles(hits.hit_min, w[hit_mask]),
        "adverse_before_hit_bp": quantiles(hits.pre_mae_bp, w[hit_mask]),
        "adverse_through_hit_bp": quantiles(hits.upper_mae_bp, w[hit_mask]),
        "adverse_misses_full_week_bp": quantiles(
            frame[~hit_mask].pre_mae_bp, w[~hit_mask]
        ),
        "adverse_until_hit_or_expiry_bp": quantiles(frame.pre_mae_bp, w),
    }


def summarize(events, controls, cfg):
    """Compare matched weeks with equal weights regardless of sampled tick count."""
    ctl = controls.copy()
    ctl["touched"] = (ctl.hit_min >= 0).astype(float)
    rates = ctl.groupby("week").touched.mean()
    matched = events[events.week.isin(rates.index)]
    weights = 1 / ctl.groupby("week").touched.transform("size")
    local = contrast(
        matched.week, (matched.hit_min >= 0).astype(float), matched.week.map(rates), cfg
    )
    directed = events[events.side != 0]
    resolved = directed[directed.race.isin(["poc", "opposite"])]
    win = (resolved.race == "poc").astype(float)
    # Integrate both random-sign assignments at exactly the same absolute distance.
    both_signs = (
        (directed.hit_min >= 0).astype(float) + (directed.opposite_min >= 0)
    ) / 2
    mid_win = np.where(
        resolved.mid_side == 0,
        0.5,
        np.where(resolved.mid_side == resolved.side, win, 1 - win),
    )
    return {
        "weeks": len(events),
        "hits": int((events.hit_min >= 0).sum()),
        "tied_peaks": int((events.peak_ties > 1).sum()),
        "poc_above": int((events.side > 0).sum()),
        "poc_below": int((events.side < 0).sum()),
        "absolute_distance_bp": quantiles(events.distance_bp),
        "all_targets": path_summary(events),
        "local": local,
        "random_levels": len(ctl),
        "local_targets": path_summary(matched),
        "local_controls": path_summary(ctl, weights),
        "race_counts": {
            k: int((events.race == k).sum())
            for k in ("poc", "opposite", "ambiguous", "neither", "at_open")
        },
        "hit_vs_coin": contrast(
            directed.week, (directed.hit_min >= 0).astype(float), both_signs, cfg
        ),
        "first_unconditional": contrast(
            directed.week,
            (directed.race == "poc").astype(float),
            directed.race.isin(["poc", "opposite"]).astype(float) / 2,
            cfg,
        ),
        "first_resolved": contrast(resolved.week, win, np.full(len(win), 0.5), cfg),
        "first_vs_midpoint_direction": contrast(resolved.week, win, mid_win, cfg),
    }


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=EXPERIMENT / "results_okx_btc")
    out = parser.parse_args().output
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(f"Refusing to overwrite {out}")
    cfg = json.loads(CONFIG.read_text())
    ts, bars, source = read_minutes(cfg)
    events, controls, excluded = build(ts, bars, cfg)
    periods = {}
    for key in ("early", "late", "full"):
        e = events if key == "full" else events[events.period == key]
        c = controls if key == "full" else controls[controls.period == key]
        periods[key] = summarize(e, c, cfg)
    primaries = [periods[k]["local"] for k in ("early", "late")]
    decision = "inconclusive"
    if all(x["ci"][0] > 0 and x["nonzero_groups"] >= 10 for x in primaries):
        decision = "promising_historical_only"
    elif all(x["ci"][1] < 0 for x in primaries):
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
    print(decision, {k: v["local"] for k, v in periods.items()})


if __name__ == "__main__":
    main()
