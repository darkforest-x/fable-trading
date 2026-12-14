"""M1-D confirmation rules for the 632-contract paired experiment.

The NY range and 2/2 pivot mask use the original Dec 6 M1 study. The only
treatment is the open of the completed confirmation bar. No trade execution.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Confirmation:
    sweep: int
    pivot: int
    bar: int
    crossed: int
    source: str


def breaks_low(open_price, close_price, low, *, strict):
    """Use only O and C from one completed hour and the pre-sweep pivot low."""
    return close_price < low and (not strict or open_price < low)


def scan_week(ohlc, pivot_lows, first_pivot, start, end, monday_high, mid, *, strict):
    """Return first M1-D confirmation in [start, end) or a terminal reason.

    Each OHLC vector is indexed by 1H bar open. A pivot p is visible only at
    the close of p+2. Freeze the low at each sweep. Re-arm the reference only
    on a new sweep high. A crossing past Mid consumes that week in both arms.
    """
    opens, highs, lows, closes = ohlc
    inside = 0
    armed = False
    sweep = pivot = crossed = None
    source = "swing22"
    for i in range(start, end):
        h, l, c = highs[i], lows[i], closes[i]
        if not armed:
            inside += int(h <= monday_high and c < monday_high)
            armed = inside >= 2 or l <= monday_high - 0.5 * (monday_high - mid)
        if not armed:
            continue
        if h > monday_high and (sweep is None or h > highs[sweep]):
            # Match the parent fallback only if there is no confirmed 2/2 low.
            p = next((j for j in range(i - 2, first_pivot - 1, -1) if pivot_lows[j]), None)
            how = "swing22"
            if p is None:
                j = max(first_pivot, i - 6)
                if j >= i:
                    continue
                p = j + int(np.argmin(lows[j:i]))
                how = "fallback6"
            if lows[p] < h:
                sweep, pivot, crossed, source = i, p, None, how
        if sweep is None or i == sweep or c >= monday_high or c >= lows[pivot]:
            continue
        if c <= mid:
            return None, "past_mid"
        if crossed is None:
            crossed = i
        if breaks_low(opens[i], c, lows[pivot], strict=strict):
            return Confirmation(sweep, pivot, i, crossed, source), "confirmed"
    if crossed is not None:
        return None, "no_full_body"
    return None, "no_break" if sweep is not None else "no_sweep"


def volatility_bins(close, times, step_ms, edges):
    """Bucket realized volatility from 288 completed 5m log returns through t."""
    # Use price differences in log space, not a cross-sectional full-sample quantile.
    sums = np.r_[0.0, np.cumsum(np.diff(np.log(close)) ** 2)]
    out = np.full(len(times), -1, dtype=np.int8)
    contiguous = times[288:] - times[:-288] == 288 * step_ms
    rv = np.sqrt(np.maximum(0., sums[288:] - sums[:-288]))
    out[288:] = np.where(contiguous, np.searchsorted(edges, rv, side="right"), -1)
    return out


def sample_indices(cm, blk, vol, blocked, start, horizon, rng, *, window):
    """Filter on past volatility, split, exact phase, ±30 days and complete horizon."""
    begin, cut, end = window
    hour = 3_600_000
    if vol[start] < 0:
        return []
    when = cm[start]
    bound = cut if when < cut else end
    lo, hi = cm.searchsorted([max(begin if when < cut else cut, when - 720*hour),
                              min(bound, when + 720*hour + 1)])
    indices = np.arange(lo, min(hi, len(cm)-horizon))
    times = cm[indices]
    keep = ((times % hour == when % hour) & (times // (6*hour) % 4 == when // (6*hour) % 4)
            & (vol[indices] == vol[start]) & (~blocked[indices])
            & (blk[indices] == blk[start]) & (blk[indices+horizon] == blk[start])
            & (cm[indices+horizon] <= bound))
    options = indices[keep]
    return rng.choice(options, size=min(len(options), 2), replace=False)
