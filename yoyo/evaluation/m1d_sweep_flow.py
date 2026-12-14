"""Independent sweep-hour flow screens on frozen native M1-D fills.

The 15m taker input is the local Binance USD-M panel used by
``m1d_flow_windows``. Hourly OHLC is rebuilt from the frozen main632 5m
parent. Labels use only the sweep hour or earlier; passive absorption itself
is not observable in these aggregate archives.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.evaluation import m1d_flow_windows as flow
from yoyo.evaluation import m1d_structure_filters as filters

BASE = filters.BASE
EXPS = [
    BASE / f"exp-m1d-sweep-{name}-um12-20261215-v1"
    for name in ("divergence", "absorption")
]
CONFIGS = [json.loads((folder / "config.json").read_text()) for folder in EXPS]
CFG = CONFIGS[0]
H = 3_600_000
STEP = filters.STEP
Q = flow.Q
S = filters.S
EVENT_COLUMNS = [
    "trade_id",
    "symbol",
    "week",
    "split",
    "sweep_ms",
    "confirm_ms",
    "entry_ms",
    "msb_close",
    "entry",
    "stop",
    "target",
    "net_r",
    "gross_r",
    "fee_r",
    "reason",
    "ambiguous",
    "interrupted",
    "source",
    "draws",
    "control",
    "excess",
    "stress_r",
    "funded",
    "control_funded",
    "control_stress",
]


def exact_hours(ts, bars, start, end):
    """Aggregate complete UTC 5m bars to hourly OHLC, or return missing counts."""
    if start % H or end % H or start >= end or (end - start) % H:
        raise ValueError("Misaligned hourly window")
    expected = np.arange(start, end, STEP, dtype=np.int64)
    a, b = np.searchsorted(ts, [start, end])
    actual = ts[a:b]
    if not np.array_equal(actual, expected):
        return None, len(expected), len(actual)
    groups = bars[a:b].reshape(-1, H // STEP, 4)
    hours = {
        "time": np.arange(start, end, H, dtype=np.int64),
        "open": groups[:, 0, 0],
        "high": groups[:, :, 1].max(axis=1),
        "low": groups[:, :, 2].min(axis=1),
        "close": groups[:, -1, 3],
    }
    return hours, len(expected), len(actual)


def divergence_tag(ts, bars, flow_bars, sweep_ms):
    """Compare the latest eligible 2/2 swing high with sweep-hour CVD.

    A candidate high must occur in the 20 hours before the sweep hour, have
    two closed hourly bars on both sides before sweep-hour open, and be below
    the sweep-hour peak. CVD sums closed 15m base taker-buy less taker-sell
    quantity from the candidate hour close through the sweep-hour close.
    """
    hours, required, available = exact_hours(ts, bars, sweep_ms - 22 * H, sweep_ms + H)
    if hours is None:
        return {
            "selected": None,
            "category": "missing_5m_hour",
            "missing_5m_bars": required - available,
            "required_5m_bars": required,
        }

    sweep = len(hours["time"]) - 1
    peak = int(hours["high"][sweep])
    pivots = []
    for i in range(2, 20):
        left = hours["high"][i - 2 : i]
        right = hours["high"][i + 1 : i + 3]
        high = int(hours["high"][i])
        if high > int(left.max()) and high > int(right.max()):
            pivots.append(i)

    if not pivots:
        return {
            "selected": None,
            "category": "no_confirmed_swing_high",
            "sweep_high": peak / S,
        }

    i = pivots[-1]
    pivot_ms = int(hours["time"][i])
    pivot_high = int(hours["high"][i])
    if pivot_high >= peak:
        return {
            "selected": None,
            "category": "no_higher_high",
            "pivot_ms": pivot_ms,
            "pivot_high": pivot_high / S,
            "sweep_high": peak / S,
        }
    sweep_close = int(hours["close"][sweep]) / S
    values = flow.signed(flow_bars, pivot_ms + H, sweep_ms + H, sweep_close)
    detail = {
        "pivot_ms": pivot_ms,
        "pivot_high": pivot_high / S,
        "sweep_high": peak / S,
        "window_start_ms": pivot_ms + H,
        "window_end_ms": sweep_ms + H,
    }
    if values is None:
        return {
            "selected": None,
            "category": "missing_flow_quarters",
            **detail,
        }
    delta, volume = values
    selected = delta < 0
    return {
        "selected": selected,
        "category": "negative_cvd" if selected else "nonnegative_cvd",
        "cvd_delta": delta,
        "base_volume": volume,
        "taker_buy_share": (1 + delta / volume) / 2,
        **detail,
    }


def absorption_tag(ts, bars, flow_bars, sweep_ms):
    """Use positive net taker buying and a red sweep hour as a proxy only."""
    hours, required, available = exact_hours(ts, bars, sweep_ms, sweep_ms + H)
    if hours is None:
        return {
            "selected": None,
            "category": "missing_5m_hour",
            "missing_5m_bars": required - available,
            "required_5m_bars": required,
        }

    sweep_open = int(hours["open"][0]) / S
    sweep_close = int(hours["close"][0]) / S
    values = flow.signed(flow_bars, sweep_ms, sweep_ms + H, sweep_close)
    detail = {"sweep_open": sweep_open, "sweep_close": sweep_close}
    if values is None:
        return {"selected": None, "category": "missing_flow_quarters", **detail}

    delta, volume = values
    red = sweep_close < sweep_open
    selected = delta > 0 and red
    if selected:
        category = "net_buy_red_hour"
    elif delta > 0:
        category = "net_buy_nonred_hour"
    elif red:
        category = "nonbuy_red_hour"
    else:
        category = "nonbuy_nonred_hour"
    return {
        "selected": selected,
        "category": category,
        "net_taker_delta": delta,
        "base_volume": volume,
        "taker_buy_share": (1 + delta / volume) / 2,
        **detail,
    }


def _unavailable_at_msb():
    """Do not use the sweep-hour close when the MSB closed before it."""
    return {"selected": None, "category": "sweep_hour_not_closed_by_msb"}


def _validate_protocol():
    keys = (
        "universe",
        "source",
        "flow_start",
        "flow_end",
        "parent",
        "labels",
        "split",
        "seed",
        "draws",
    )
    for folder, cfg in zip(EXPS, CONFIGS):
        if cfg["experiment_id"] != folder.name or any(cfg[k] != CFG[k] for k in keys):
            raise ValueError("Mismatched sweep-flow protocol")
        if cfg["feature"] not in ("divergence", "absorption"):
            raise ValueError("Unknown sweep-flow feature")
    if len({cfg["feature"] for cfg in CONFIGS}) != 2:
        raise ValueError("Expected two independent feature configs")
    if flow.CFG["universe"] != CFG["universe"] or any(
        flow.CFG[k] != CFG[k]
        for k in ("source", "flow_start", "flow_end", "parent", "labels", "split")
    ):
        raise ValueError("Flow reader config drift")
    if Path(CFG["source"]) != flow.ROOT:
        raise ValueError("Flow input root drift")


def _load_parent_5m(symbol, coverage):
    end = filters.source.ms(filters.source.CFG["end"]["um632"])
    ts, raw = filters.source.load_data("um632", symbol, end)
    ts = np.asarray(ts, dtype=np.int64)
    gaps = int((np.diff(ts) != STEP).sum()) if len(ts) > 1 else 0
    expected = (coverage.bars, coverage.first, coverage.last, coverage.gaps)
    actual = (
        len(ts),
        int(ts[0]) if len(ts) else None,
        int(ts[-1]) if len(ts) else None,
        gaps,
    )
    if actual != expected or np.any(ts % STEP) or np.any(np.diff(ts) <= 0):
        raise ValueError((symbol, "5m parent UTC clock drift", actual, expected))
    prices = np.column_stack(raw)
    if not np.isfinite(prices).all() or np.any(prices <= 0) or np.any(prices >= 1e6):
        raise ValueError((symbol, "invalid 5m parent prices"))
    bars = np.rint(prices * S).astype(np.int64)
    path = filters.source.D / "data_5m" / f"{symbol}.npz"
    stat = path.stat()
    audit = {
        "bytes": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
        "rows": len(ts),
        "first_ms": int(ts[0]),
        "last_ms": int(ts[-1]),
        "gaps": gaps,
        "utc_5m_aligned": True,
    }
    return ts, bars, audit


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--subdir", default="results")
    args = parser.parse_args()
    _validate_protocol()
    if not all((flow.ROOT / name).is_dir() for name in ("metrics", "klines15m")):
        raise FileNotFoundError(flow.ROOT)

    std, coverage = filters.standard("um632")
    population = std[std.symbol.isin(CFG["universe"])]
    start, end = [
        int(pd.Timestamp(CFG[k]).timestamp() * 1000) for k in ("flow_start", "flow_end")
    ]
    cohort = population[
        population.sweep_ms.ge(start) & population.confirm_ms.le(end)
    ].copy()
    panel = flow.Panel()
    tagged = {"divergence": [], "absorption": []}
    five_minute_files = {}

    for symbol, group in cohort.groupby("symbol", sort=True):
        if symbol not in coverage:
            raise ValueError(f"Missing parent coverage for {symbol}")
        ts, bars, five_minute_files[symbol] = _load_parent_5m(symbol, coverage[symbol])
        for row in group.sort_values("confirm_ms").itertuples():
            sweep_ms = int(row.sweep_ms)
            if not (sweep_ms % H == 0 and sweep_ms < row.confirm_ms < row.entry_ms):
                raise ValueError((symbol, "invalid sweep/MSB/entry UTC sequence"))
            if row.confirm_ms < sweep_ms + H:
                tagged["divergence"].append(
                    {"trade_id": row.trade_id, **_unavailable_at_msb()}
                )
                tagged["absorption"].append(
                    {"trade_id": row.trade_id, **_unavailable_at_msb()}
                )
                continue
            flow_bars = panel.bars(symbol, sweep_ms - 20 * H, sweep_ms + H)
            divergence = divergence_tag(ts, bars, flow_bars, sweep_ms)
            absorption = absorption_tag(ts, bars, flow_bars, sweep_ms)
            tagged["divergence"].append({"trade_id": row.trade_id, **divergence})
            tagged["absorption"].append({"trade_id": row.trade_id, **absorption})

    if not any(value is not None for value in panel.files.values()):
        raise ValueError("No usable 15m flow archives")
    audit = {
        "files": dict(sorted(panel.files.items())),
        "five_minute_parent": five_minute_files,
        "standard_um632": len(std),
        "panel_symbols": len(population),
        "in_archive_time": len(cohort),
        "unavailable_time": len(population) - len(cohort),
    }
    base = cohort[EVENT_COLUMNS]
    for feature, folder in zip((cfg["feature"] for cfg in CONFIGS), EXPS):
        labels = pd.DataFrame(tagged[feature])
        data = base.merge(labels, on="trade_id", validate="1:1")
        filters.save(
            folder, folder / args.subdir, {"um12": data}, Path(__file__), audit
        )


if __name__ == "__main__":
    run()
