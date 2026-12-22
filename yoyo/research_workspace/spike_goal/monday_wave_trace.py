"""Trace the original V7 Monday pending-wave lifecycle on completed 5m bars.

This is a signal-event audit of ``position_events.detect``. It uses the same
causal H1 trend, Monday anchor availability, sweep test, deeper-wave replacement,
18-bar expiry, 24-bar cooldown, MSB fallback, and confirmation close. Replacement
indices identify bars whose deeper extreme becomes observable at that bar close.
No risk, boundary, account, or PnL filtering is applied.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import position_events as events


COLUMNS = [
    "side",
    "first_sweep_i",
    "sweep_i",
    "reclaim_i",
    "later_reclaim_i",
    "confirm_i",
    "replacements",
    "level",
    "msb",
    "stop",
]


def trace(frame: pd.DataFrame) -> pd.DataFrame:
    """Return every Monday-anchor V7 confirmation and its pending-wave history.

    Indices are zero-based positions in ``frame``. ``replacements`` is a list
    of indices for each deeper replacement after the first sweep. ``reclaim_i``
    is the earliest strict close back inside the anchor from the final sweep
    bar onward; ``later_reclaim_i`` starts at the next bar. Both are known by
    the confirmation close. The input must be a continuous, ascending, UTC
    open-stamped 5m OHLC frame, as returned by ``position_events.load``.
    """
    missing = set(["ts", *events.OHLC]) - set(frame.columns)
    if missing:
        raise ValueError(f"frame is missing required columns: {sorted(missing)}")
    if frame.empty:
        return pd.DataFrame(columns=COLUMNS)

    data = frame[["ts", *events.OHLC]].reset_index(drop=True)
    ts = data.ts.to_numpy()
    if not np.issubdtype(ts.dtype, np.integer):
        raise TypeError("ts must contain integer UTC milliseconds")
    if ts[0] % events.STEP or (np.diff(ts) != events.STEP).any():
        raise ValueError("ts must be an ascending, continuous 5m grid")

    hour = events.hourly(data)
    trend, atr, _ = events.features(data, hour)
    monday = events.anchors(ts, events.mondays(hour))
    low, high, ready = monday
    op, hi, lo, close = data[events.OHLC].to_numpy().T
    tops, bottoms = events.pivots(hi, 1), events.pivots(lo, -1)
    rows: list[dict] = []

    for side in (1, -1):
        extreme, opposite, pivot_series = (lo, hi, tops) if side == 1 else (hi, lo, bottoms)
        price = low if side == 1 else high
        swept = (
            (trend == side)
            & (side * (price - extreme) > 0)
            & (side * (close - price) > -1.5 * atr)
            & (side * (opposite - price) >= 0)
        )

        cooldown = -1
        active = False
        first_start = start = -1
        level = pivot = np.nan
        replacements: list[int] = []

        for i in range(12, len(ts)):
            if trend[i] != side:
                active = False
                continue
            if i < cooldown:
                continue

            if swept[i] and (not active or side * (extreme[i] - extreme[start]) < 0):
                if active:
                    replacements.append(i)
                else:
                    first_start = i
                    replacements = []
                active, start, level = True, i, price[i]
                pivot = (
                    pivot_series[i]
                    if np.isfinite(pivot_series[i])
                    else level + side * 1.5 * atr[i]
                )

            if not active:
                continue
            if i - start > 18 or side * (close[i] - extreme[start]) < 0:
                active = False
                continue
            if i == start or side * (close[i] - level) <= 0 or side * (close[i] - pivot) <= 0:
                continue

            reclaim = next(
                j for j in range(start, i + 1) if side * (close[j] - level) > 0
            )
            later_reclaim = next(
                (j for j in range(start + 1, i + 1) if side * (close[j] - level) > 0),
                None,
            )
            stop = extreme[start] - side * 0.20 * atr[i]
            rows.append(
                dict(
                    side=side,
                    first_sweep_i=first_start,
                    sweep_i=start,
                    reclaim_i=reclaim,
                    later_reclaim_i=later_reclaim,
                    confirm_i=i,
                    replacements=list(replacements),
                    level=float(level),
                    msb=float(pivot),
                    stop=float(stop),
                )
            )
            cooldown, active = i + 24, False

    return pd.DataFrame(rows, columns=COLUMNS).sort_values(
        ["confirm_i", "side"], kind="stable"
    ).reset_index(drop=True)
