"""Extract confirmed H1 SwingBox anchors with the native V7 lifecycle.

This is a dependency-free Python translation of
``SpikeDesktop/Core/PlaybookV7RangeEngine.swift``: ``swingProfile(.h1)``
(lines 26-45), ``computeATR`` (427-449), and the confirmed portion of
``computeSwingBox`` (468-709). It returns only confirmed boxes; the native
function's optional final provisional display preview is intentionally omitted
because this API has no phase field and the preview is not prefix-stable.
All output timestamps are UTC epoch milliseconds. The input contract mirrors
native confirmed, valid H1 candles and permits gaps, which reset swing state.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


HOUR_MS = 3_600_000
_ATR_LENGTH = 14
_FLANK = 3
_MIN_SPAN_ATR = 2.8
_MIN_SPAN_PCT = 1.80
_MIN_FORM_BARS = 10
_MAX_FORM_BARS = 72
_ALIGN_TOL_FRAC = 0.22
_MIN_REJECT_FRAC = 0.20
_COLUMNS = ("ts", "open", "high", "low", "close")


def _validated_arrays(hour: pd.DataFrame) -> tuple[np.ndarray, ...]:
    if not isinstance(hour, pd.DataFrame):
        raise TypeError("hour must be a pandas DataFrame")
    if not isinstance(hour.index, pd.RangeIndex) or not hour.index.equals(
        pd.RangeIndex(len(hour))
    ):
        raise ValueError("hour must use an integer RangeIndex from 0")
    missing = [column for column in _COLUMNS if column not in hour.columns]
    if missing:
        raise ValueError(f"hour is missing required columns: {missing}")
    if hour["ts"].dtype != np.dtype("int64"):
        raise TypeError("hour.ts must have dtype int64")
    for column in _COLUMNS[1:]:
        if not pd.api.types.is_float_dtype(hour[column].dtype):
            raise TypeError(f"hour.{column} must have a floating-point dtype")

    ts = hour["ts"].to_numpy(copy=False)
    o = hour["open"].to_numpy(dtype=np.float64, copy=False)
    h = hour["high"].to_numpy(dtype=np.float64, copy=False)
    low = hour["low"].to_numpy(dtype=np.float64, copy=False)
    c = hour["close"].to_numpy(dtype=np.float64, copy=False)
    if ts.size and (np.any(ts <= 0) or np.any(ts % HOUR_MS != 0)):
        raise ValueError("hour.ts must contain positive UTC H1 open timestamps")
    if ts.size > 1 and np.any(np.diff(ts) <= 0):
        raise ValueError("hour.ts must be strictly increasing")
    if not all(np.isfinite(values).all() for values in (o, h, low, c)):
        raise ValueError("OHLC values must be finite")
    if ts.size and (
        np.any(np.minimum.reduce((o, h, low, c)) <= 0)
        or np.any(h < np.maximum.reduce((o, c, low)))
        or np.any(low > np.minimum.reduce((o, c, h)))
    ):
        raise ValueError("hour contains invalid OHLC candles")
    return ts, o, h, low, c


def _atr(high: np.ndarray, low: np.ndarray, close: np.ndarray) -> np.ndarray:
    """Match native computeATR's simple rolling mean, including its warm-up."""
    n = len(close)
    if not n:
        return np.empty(0, dtype=np.float64)
    tr = np.empty(n, dtype=np.float64)
    tr[0] = max(0.0, high[0] - low[0])
    for i in range(1, n):
        tr[i] = max(high[i], close[i - 1]) - min(low[i], close[i - 1])

    result = np.empty(n, dtype=np.float64)
    total = 0.0
    for i, value in enumerate(tr):
        total += value
        if i >= _ATR_LENGTH:
            total -= tr[i - _ATR_LENGTH]
            result[i] = total / _ATR_LENGTH
        else:
            result[i] = total / (i + 1)
    return result


def boxes(hour: pd.DataFrame) -> list[tuple[int, int | None, float, float]]:
    """Return confirmed H1 boxes as ``(ready_ms, invalidated_ms, low, high)``.

    Bars are expected to be valid, closed UTC H1 candles in ascending order.
    A missing hour resets pivot history and invalidates the latest active box at
    the next candle's open, matching ``computeSwingBox(.h1)``. Price breaks are
    confirmed on a closed bar and timestamped at that bar's close.
    """
    ts, opens, highs, lows, closes = _validated_arrays(hour)
    n = len(ts)
    if n <= max(_ATR_LENGTH, 2 * _FLANK) + 2:
        return []

    atr = _atr(highs, lows, closes)
    swing_highs: list[tuple[int, float]] = []
    swing_lows: list[tuple[int, float]] = []
    confirmed: list[list[int | float | None]] = []
    start = 0

    def is_broken(box_high: float, box_low: float, i: int) -> bool:
        if i <= start:
            return False
        ref_atr = max(float(atr[i]), 1e-9)
        up_two_close = (
            closes[i - 1] > box_high
            and closes[i] > box_high
            and closes[i] - box_high >= 0.35 * ref_atr
        )
        down_two_close = (
            closes[i - 1] < box_low
            and closes[i] < box_low
            and box_low - closes[i] >= 0.35 * ref_atr
        )
        up_impulse = closes[i] - box_high >= 1.50 * ref_atr and closes[i] > opens[i]
        down_impulse = box_low - closes[i] >= 1.50 * ref_atr and closes[i] < opens[i]
        three_close_break = (
            i >= start + 2
            and (
                (closes[i - 2] > box_high and closes[i - 1] > box_high and closes[i] > box_high)
                or (closes[i - 2] < box_low and closes[i - 1] < box_low and closes[i] < box_low)
            )
        )
        return up_two_close or down_two_close or up_impulse or down_impulse or three_close_break

    for i in range(n):
        if i > start and ts[i] - ts[i - 1] != HOUR_MS:
            swing_highs.clear()
            swing_lows.clear()
            if confirmed and confirmed[-1][1] is None:
                confirmed[-1][1] = int(ts[i])
            start = i
            continue

        if i - start < _ATR_LENGTH:
            continue

        ref_atr = max(float(atr[i]), 1e-9)
        if confirmed and confirmed[-1][1] is None:
            box_high = float(confirmed[-1][3])
            box_low = float(confirmed[-1][2])
            if is_broken(box_high, box_low, i):
                confirmed[-1][1] = int(ts[i] + HOUR_MS)

        pivot = i - _FLANK
        if pivot < start + _FLANK:
            continue

        is_swing_high = True
        is_swing_low = True
        for k in range(pivot - _FLANK, pivot):
            if highs[k] > highs[pivot]:
                is_swing_high = False
            if lows[k] < lows[pivot]:
                is_swing_low = False
        for k in range(pivot + 1, i + 1):
            if highs[k] >= highs[pivot]:
                is_swing_high = False
            if lows[k] <= lows[pivot]:
                is_swing_low = False

        if is_swing_high:
            swing_highs.append((pivot, float(highs[pivot])))
            if len(swing_highs) > 14:
                del swing_highs[0]
        if is_swing_low:
            swing_lows.append((pivot, float(lows[pivot])))
            if len(swing_lows) > 14:
                del swing_lows[0]

        if confirmed and confirmed[-1][1] is None:
            continue
        if not (is_swing_high or is_swing_low):
            continue

        previous_ready = float(confirmed[-1][0]) if confirmed else -float("inf")
        candidate: tuple[float, float] | None = None

        if is_swing_high and len(swing_highs) >= 2:
            h2_idx, h2_price = swing_highs[-1]
            for h1_idx, h1_price in reversed(swing_highs[:-1]):
                span_bars = i - h1_idx + 1
                if span_bars < _MIN_FORM_BARS or span_bars > _MAX_FORM_BARS:
                    continue
                if ts[h1_idx] < previous_ready:
                    break
                middle_lows = [
                    (idx, price)
                    for idx, price in swing_lows
                    if h1_idx < idx < h2_idx
                ]
                if not middle_lows:
                    continue
                _, box_low = min(middle_lows, key=lambda item: item[1])
                box_high = max(h1_price, h2_price)
                span = box_high - box_low
                if span <= 0 or box_low <= 0:
                    continue
                if abs(h1_price - h2_price) > _ALIGN_TOL_FRAC * span:
                    continue
                if span < _MIN_SPAN_ATR * ref_atr or span / box_low * 100.0 < _MIN_SPAN_PCT:
                    continue
                segment_high = float(np.max(highs[h1_idx : i + 1]))
                segment_low = float(np.min(lows[h1_idx : i + 1]))
                inside = np.count_nonzero(
                    (closes[h1_idx : i + 1] >= box_low)
                    & (closes[h1_idx : i + 1] <= box_high)
                )
                if segment_high > box_high + 0.15 * span or segment_low < box_low - 0.15 * span:
                    continue
                if inside / span_bars < 0.85:
                    continue
                if not (closes[i] > box_low and closes[i] < box_high):
                    continue
                if box_high - closes[i] < _MIN_REJECT_FRAC * span:
                    continue
                candidate = (box_low, box_high)
                break

        if candidate is None and is_swing_low and len(swing_lows) >= 2:
            l2_idx, l2_price = swing_lows[-1]
            for l1_idx, l1_price in reversed(swing_lows[:-1]):
                span_bars = i - l1_idx + 1
                if span_bars < _MIN_FORM_BARS or span_bars > _MAX_FORM_BARS:
                    continue
                if ts[l1_idx] < previous_ready:
                    break
                middle_highs = [
                    (idx, price)
                    for idx, price in swing_highs
                    if l1_idx < idx < l2_idx
                ]
                if not middle_highs:
                    continue
                _, box_high = max(middle_highs, key=lambda item: item[1])
                box_low = min(l1_price, l2_price)
                span = box_high - box_low
                if span <= 0 or box_low <= 0:
                    continue
                if abs(l1_price - l2_price) > _ALIGN_TOL_FRAC * span:
                    continue
                if span < _MIN_SPAN_ATR * ref_atr or span / box_low * 100.0 < _MIN_SPAN_PCT:
                    continue
                segment_high = float(np.max(highs[l1_idx : i + 1]))
                segment_low = float(np.min(lows[l1_idx : i + 1]))
                inside = np.count_nonzero(
                    (closes[l1_idx : i + 1] >= box_low)
                    & (closes[l1_idx : i + 1] <= box_high)
                )
                if segment_high > box_high + 0.15 * span or segment_low < box_low - 0.15 * span:
                    continue
                if inside / span_bars < 0.85:
                    continue
                if not (closes[i] > box_low and closes[i] < box_high):
                    continue
                if closes[i] - box_low < _MIN_REJECT_FRAC * span:
                    continue
                candidate = (box_low, box_high)
                break

        if candidate is not None:
            confirmed.append([int(ts[i] + HOUR_MS), None, candidate[0], candidate[1]])

    return [
        (int(ready), None if invalidated is None else int(invalidated), float(low), float(high))
        for ready, invalidated, low, high in confirmed
    ]
