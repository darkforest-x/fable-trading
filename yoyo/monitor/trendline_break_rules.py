"""Project the 4H main resistance line onto 1H closes.

The source is the default resistance engine in
``yoyo/evaluation/pine/spike_signal_cloud_v1_9.pine`` (4H line-selection V1.3).
This module only detects the first 1H close crossing each known, still-active
line. Two 4H closes can retire the line under Pine's rules; the hourly signal
itself needs only one confirmed crossover and no cloud filter.

Input bars are mappings with ``time`` (UTC bar-open milliseconds) and numeric
``open/high/low/close`` values. Only bars whose full interval has closed by
``asof_ms`` participate. Every returned event is an observation, not an order.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

FOUR_HOUR_MS = 4 * 60 * 60 * 1000
ONE_HOUR_MS = 60 * 60 * 1000
FIVE_MINUTE_MS = 5 * 60 * 1000
TIMEFRAME_MS = {"5m": FIVE_MINUTE_MS, "1H": ONE_HOUR_MS}
WINDOW = 360
TAIL = 24
SWING = 3
MIN_SPAN = 72
TOUCH_GAP = 24
NEAR_ATR = 0.65
MAX_GAP_ATR = 5.0
BREAK_BUFFER_ATR = 0.15
PREBREAK_LOW_BARS = 11


@dataclass(frozen=True)
class _Bar:
    time: int
    open: float
    high: float
    low: float
    close: float


@dataclass(frozen=True)
class _Pivot:
    x: int
    time: int
    price: float
    atr: float


@dataclass
class _Candidate:
    a: _Pivot
    b: _Pivot
    touches: int
    fit: float = 0.0

    def level_at_index(self, x: float) -> float:
        return self.b.price + (self.b.price - self.a.price) * (x - self.b.x) / (self.b.x - self.a.x)

    def level_at_time(self, timestamp: int) -> float:
        return self.b.price + (self.b.price - self.a.price) * (timestamp - self.b.time) / (self.b.time - self.a.time)


@dataclass
class _Line:
    a: _Pivot
    b: _Pivot
    born_ms: int
    known_ms: int
    retired_ms: int | None = None
    touch_until_ms: int | None = None
    broken: bool = False
    extended_until_ms: int | None = None

    def level_at_time(self, timestamp: int) -> float:
        return self.b.price + (self.b.price - self.a.price) * (timestamp - self.b.time) / (self.b.time - self.a.time)


def _integer(value: Any, field: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{field} must be an integer")
    try:
        parsed = int(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{field} must be an integer") from exc
    if isinstance(value, float) and not value.is_integer():
        raise ValueError(f"{field} must be an integer")
    return parsed


def _closed_bars(rows: Sequence[Mapping[str, Any]], period_ms: int, asof_ms: int) -> list[_Bar]:
    if isinstance(rows, (str, bytes)) or not isinstance(rows, Sequence):
        raise ValueError("bars must be a sequence of OHLC mappings")
    bars: list[_Bar] = []
    for row in rows:
        if not isinstance(row, Mapping):
            raise ValueError("each bar must be an OHLC mapping")
        timestamp = _integer(row.get("time"), "bar time")
        if timestamp + period_ms > asof_ms:
            continue
        values: dict[str, float] = {}
        for name in ("open", "high", "low", "close"):
            try:
                number = float(row[name])
            except (KeyError, TypeError, ValueError, OverflowError) as exc:
                raise ValueError(f"bar {name} must be finite") from exc
            if not math.isfinite(number):
                raise ValueError(f"bar {name} must be finite")
            values[name] = number
        if values["high"] < max(values["open"], values["close"], values["low"]):
            raise ValueError("bar high must be at least open, low, and close")
        if values["low"] > min(values["open"], values["close"], values["high"]):
            raise ValueError("bar low must be at most open, high, and close")
        bars.append(_Bar(timestamp, **values))

    bars.sort(key=lambda bar: bar.time)
    if any(left.time == right.time for left, right in zip(bars, bars[1:])):
        raise ValueError("bar times must be unique")
    return bars


def _pine_atr(bars: Sequence[_Bar], length: int = 14) -> np.ndarray:
    """Pine ta.atr(14): SMA seed of true range, then Wilder RMA."""
    n = len(bars)
    out = np.full(n, np.nan, dtype=float)
    if n == 0:
        return out
    high = np.fromiter((bar.high for bar in bars), dtype=float, count=n)
    low = np.fromiter((bar.low for bar in bars), dtype=float, count=n)
    close = np.fromiter((bar.close for bar in bars), dtype=float, count=n)
    previous = np.r_[np.nan, close[:-1]]
    true_range = np.where(np.isnan(previous), high - low,
                          np.maximum(high - low, np.maximum(np.abs(high - previous), np.abs(low - previous))))
    if n < length:
        return out
    out[length - 1] = true_range[:length].mean()
    for i in range(length, n):
        out[i] = out[i - 1] + (true_range[i] - out[i - 1]) / length
    return out


def _confirmed_pivots(high: np.ndarray) -> np.ndarray:
    """Return pivot highs on their confirmation bar; TradingView allows left ties."""
    confirmed = np.zeros(len(high), dtype=bool)
    for pivot in range(SWING, len(high) - SWING):
        left = high[pivot - SWING:pivot]
        right = high[pivot + 1:pivot + SWING + 1]
        if high[pivot] >= left.max() and high[pivot] > right.max():
            confirmed[pivot + SWING] = True
    return confirmed


def _outranks(candidate: _Candidate, other: _Candidate | None) -> bool:
    return other is None or candidate.touches > other.touches or (
        candidate.touches == other.touches and candidate.fit < other.fit)


def _select_lines(bars: Sequence[_Bar], asof_ms: int) -> list[_Line]:
    """Causal port of V1.9's default 4H resistance line state machine."""
    n = len(bars)
    if n < 2 * SWING + 1:
        return []
    high = np.fromiter((bar.high for bar in bars), dtype=float, count=n)
    open_ = np.fromiter((bar.open for bar in bars), dtype=float, count=n)
    close = np.fromiter((bar.close for bar in bars), dtype=float, count=n)
    atr = _pine_atr(bars)
    confirmed = _confirmed_pivots(high)
    pivots: list[_Pivot] = []
    pending: _Candidate | None = None
    due: int | None = None
    current: _Candidate | None = None
    current_line: _Line | None = None
    ended_at_index: int | None = None
    above_count = 0
    lines: list[_Line] = []

    def clean(candidate: _Candidate, x: int) -> bool:
        idx = np.arange(candidate.a.x, x + 1)
        levels = candidate.level_at_index(idx)
        atr_window = atr[idx]
        wick_bad = high[idx] > levels + 0.30 * atr_window
        body_bad = np.maximum(open_[idx], close[idx]) > levels + 0.10 * atr_window
        if bool(np.any(wick_bad | body_bad)):
            return False
        valid = np.isfinite(atr_window) & (atr_window > 0)
        gaps = np.maximum(levels[valid] - high[idx][valid], 0.0) / atr_window[valid]
        candidate.fit = float(gaps.mean()) if len(gaps) else 0.0
        return candidate.fit <= MAX_GAP_ATR

    def pick(b: _Pivot, closing: float, x: int) -> _Candidate | None:
        best: _Candidate | None = None
        for idx, a in enumerate(pivots):
            if idx == len(pivots) - 1:
                break
            if b.x - a.x < max(MIN_SPAN, 2 * TOUCH_GAP) or a.price - b.price < 2 * b.atr:
                continue
            test = _Candidate(a, b, 2)
            last_touch = a.x
            for middle in pivots[idx + 1:]:
                if middle.x > b.x - TOUCH_GAP:
                    break
                if (middle.x - last_touch >= TOUCH_GAP and
                        abs(middle.price - test.level_at_index(middle.x)) <= NEAR_ATR * middle.atr):
                    test.touches += 1
                    last_touch = middle.x
            if test.touches >= 3 and closing <= test.level_at_index(x) and clean(test, x):
                if _outranks(test, best):
                    best = test
        return best

    for x, bar in enumerate(bars):
        closing = bar.close
        if current is not None and ended_at_index is None:
            value = current.level_at_index(x)
            above_count = above_count + 1 if closing > value + BREAK_BUFFER_ATR * atr[x] else 0
            broken = above_count >= 2
            aged = x - current.a.x >= WINDOW
            if broken or aged:
                if current_line is not None:
                    current_line.retired_ms = bar.time + FOUR_HOUR_MS
                    if broken:
                        current_line.broken = True
                        current_line.extended_until_ms = bar.time + (1 + WINDOW) * FOUR_HOUR_MS
                    elif aged:
                        current_line.touch_until_ms = bar.time + (1 + TAIL) * FOUR_HOUR_MS
                ended_at_index = x
                above_count = 0
                pending = None
                due = None

        if confirmed[x] and math.isfinite(float(atr[x - SWING])):
            pivot = _Pivot(x - SWING, bars[x - SWING].time, float(high[x - SWING]), float(atr[x - SWING]))
            while pivots and x - pivots[0].x > WINDOW:
                pivots.pop(0)
            active = current is not None and ended_at_index is None
            search = (current.level_at_index(x) - closing > 3 * atr[x] if active
                      else ended_at_index is None or pivot.x - ended_at_index >= TOUCH_GAP)
            if search and len(pivots) >= 2:
                candidate = pick(pivot, closing, x)
                if candidate is not None:
                    distinct = (not active or (candidate.a.x > current.b.x and
                                               candidate.level_at_index(x) < current.level_at_index(x)))
                    if distinct and _outranks(candidate, pending):
                        if pending is None:
                            due = x + 2 * SWING
                        pending = candidate
            pivots.append(pivot)

        if pending is not None and due is not None and x >= due:
            active = current is not None and ended_at_index is None
            still_relevant = (not active or
                              (current.level_at_index(x) - closing > 3 * atr[x] and
                               pending.level_at_index(x) < current.level_at_index(x)))
            if (still_relevant and x - pending.a.x <= WINDOW and
                    closing <= pending.level_at_index(x) and clean(pending, x)):
                # The replacement is not knowable until this 4H bar closes.
                known_ms = bar.time + FOUR_HOUR_MS
                if current_line is not None:
                    if active:
                        current_line.retired_ms = known_ms
                    if current_line.touch_until_ms is not None and current_line.touch_until_ms > known_ms:
                        current_line.touch_until_ms = known_ms
                    if current_line.extended_until_ms is not None and current_line.extended_until_ms > known_ms:
                        current_line.extended_until_ms = known_ms
                current = pending
                current_line = _Line(pending.a, pending.b, bar.time, known_ms)
                lines.append(current_line)
                ended_at_index = None
                above_count = 0
            pending = None
            due = None

    # Do not expose source state after asof, even if the caller passed extra bars.
    return [line for line in lines if line.known_ms <= asof_ms]


def _lines_by_contiguous_4h_segment(bars: Sequence[_Bar], asof_ms: int) -> list[_Line]:
    """Reset the Pine-style state at every missing or misaligned 4H bar."""
    if not bars:
        return []
    segments: list[list[_Bar]] = []
    current = [bars[0]]
    for bar in bars[1:]:
        if bar.time - current[-1].time == FOUR_HOUR_MS:
            current.append(bar)
        else:
            segments.append(current)
            current = [bar]
    segments.append(current)

    lines: list[_Line] = []
    for index, segment in enumerate(segments):
        # Treat source gaps as missing market data: reset the ATR warmup as well
        # as pivot/line state so old prices cannot seed a new segment.
        segment_lines = _select_lines(segment, asof_ms)
        # A segment is valid only through the close of the immediately
        # following 4H interval. This lets completed 1H candles inside a
        # currently forming 4H bar use the last known line, but prevents a
        # stale tail or a long 4H gap from extending it indefinitely. Subtract
        # 1ms so a crossing at the missing 4H close itself is not certified.
        valid_until_ms = segment[-1].time + 2 * FOUR_HOUR_MS - 1
        if index + 1 < len(segments):
            valid_until_ms = min(valid_until_ms, segments[index + 1][0].time - 1)
        for line in segment_lines:
            if line.retired_ms is None or line.retired_ms > valid_until_ms:
                line.retired_ms = valid_until_ms
            if line.touch_until_ms is not None and line.touch_until_ms > valid_until_ms:
                line.touch_until_ms = valid_until_ms
            if line.extended_until_ms is not None and line.extended_until_ms > valid_until_ms:
                line.extended_until_ms = valid_until_ms
        lines.extend(segment_lines)
    return lines


def live_display_line(four_hour: Sequence[Mapping[str, Any]], asof_ms: int) -> dict[str, Any] | None:
    """Return the currently displayed live V1.9 4H trendline (matches chart `isLive`).

    Unlike `current_resistance_line`, a broken latest line remains live/extended
    for up to `WINDOW` 4H bars until a newer resistance line replaces it, matching
    `SpikeCloudV19Engine.compute4HTrendlines` (`isLive = latest && (ended == nil || extended)`).
    """
    cutoff = _integer(asof_ms, "asof_ms")
    source = _closed_bars(four_hour, FOUR_HOUR_MS, cutoff)
    if not source:
        return None
    segments: list[list[_Bar]] = []
    cur_seg = [source[0]]
    for bar in source[1:]:
        if bar.time - cur_seg[-1].time == FOUR_HOUR_MS:
            cur_seg.append(bar)
        else:
            segments.append(cur_seg)
            cur_seg = [bar]
    segments.append(cur_seg)
    latest_seg = segments[-1]
    if latest_seg[-1].time + 2 * FOUR_HOUR_MS - 1 < cutoff:
        return None
    seg_lines = _select_lines(latest_seg, cutoff)
    if not seg_lines:
        return None
    latest = seg_lines[-1]
    if latest.a.time >= latest.b.time or latest.known_ms > cutoff:
        return None
    is_live = (latest.retired_ms is None) or (
        latest.broken and (latest.extended_until_ms is None or cutoff < latest.extended_until_ms)
    )
    if not is_live:
        return None
    level_now = latest.level_at_time(cutoff)
    if not math.isfinite(level_now) or level_now <= 0:
        return None
    return {
        "a_ms": latest.a.time,
        "a_price": latest.a.price,
        "b_ms": latest.b.time,
        "b_price": latest.b.price,
        "broken": bool(latest.broken),
        "known_ms": latest.known_ms,
        "born_ms": latest.born_ms,
    }


def current_resistance_line(four_hour: Sequence[Mapping[str, Any]], asof_ms: int) -> dict[str, Any] | None:
    """Return the current known V1.9 4H resistance line, if one is active.

    This uses the same closed-bar state machine and source-gap resets as
    ``events``. A valid breakout is not required for a line to be returned;
    callers can therefore draw the current candidate on an ordinary chart.
    """
    cutoff = _integer(asof_ms, "asof_ms")
    source = _closed_bars(four_hour, FOUR_HOUR_MS, cutoff)
    if not source:
        return None
    active = [line for line in _lines_by_contiguous_4h_segment(source, cutoff)
              if line.known_ms <= cutoff and (line.retired_ms is None or cutoff < line.retired_ms)]
    if not active:
        return None
    line = max(active, key=lambda item: (item.known_ms, item.b.time))
    return {
        "a_ms": line.a.time,
        "a_price": line.a.price,
        "b_ms": line.b.time,
        "b_price": line.b.price,
        "known_ms": line.known_ms,
        "born_ms": line.born_ms,
        "retired_ms": line.retired_ms,
        "asof_ms": cutoff,
    }


def _line_level(a_ms: int, a_price: float, b_ms: int, b_price: float, timestamp: int) -> float:
    return b_price + (b_price - a_price) * (timestamp - b_ms) / (b_ms - a_ms)


def _touch_identity(symbol: str, a_ms: int, b_ms: int, candle_ms: int, timeframe: str) -> str:
    prefix = "trendline-v1.9-4h-to-5m-touch" if timeframe == "5m" else "trendline-v1.9-4h-to-1h-touch"
    identity = f"{prefix}|{symbol}|{a_ms}|{b_ms}|{candle_ms}"
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]


def _prebreak_meta(chart: Sequence[_Bar], current_index: int) -> dict[str, Any]:
    start_index = max(0, current_index - PREBREAK_LOW_BARS + 1)
    window = chart[start_index:current_index + 1]
    complete = len(window) == PREBREAK_LOW_BARS and all(
        right.time - left.time == ONE_HOUR_MS for left, right in zip(window, window[1:])
    )
    return {
        "prebreak_low": min(bar.low for bar in window) if complete else None,
        "prebreak_low_start_ms": window[0].time if complete else None,
        "prebreak_low_end_ms": chart[current_index].time,
        "prebreak_low_bars": PREBREAK_LOW_BARS if complete else len(window),
    }


def _finite_float(value: Any, field: str) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{field} must be finite") from exc
    if not math.isfinite(parsed):
        raise ValueError(f"{field} must be finite")
    return parsed


def active_resistance_lines(four_hour: Sequence[Mapping[str, Any]], asof_ms: int) -> list[dict[str, Any]]:
    """Return all currently active or tail-eligible V1.9 4H resistance lines as of ``asof_ms``."""
    cutoff = _integer(asof_ms, "asof_ms")
    source = _closed_bars(four_hour, FOUR_HOUR_MS, cutoff)
    if not source:
        return []
    result: list[dict[str, Any]] = []
    for line in _lines_by_contiguous_4h_segment(source, cutoff):
        if line.a.time >= line.b.time or line.known_ms > cutoff:
            continue
        touch_limit_ms = line.touch_until_ms if line.touch_until_ms is not None else line.retired_ms
        if touch_limit_ms is not None and cutoff >= touch_limit_ms:
            continue
        result.append({
            "a_ms": line.a.time,
            "a_price": line.a.price,
            "b_ms": line.b.time,
            "b_price": line.b.price,
            "born_ms": line.born_ms,
            "known_ms": line.known_ms,
            "retired_ms": line.retired_ms,
            "touch_until_ms": line.touch_until_ms,
        })
    result.sort(key=lambda item: (item["known_ms"], item["b_ms"]))
    return result


def detect_touch_on_line(symbol: str, line: Mapping[str, Any], previous: Mapping[str, Any],
                         current: Mapping[str, Any], *, timeframe: str = "5m") -> dict[str, Any] | None:
    """Detect whether ``previous`` -> ``current`` wicks up to touch ``line`` without closing above it."""
    if not isinstance(symbol, str) or not symbol:
        raise ValueError("symbol must be a non-empty string")
    if timeframe not in TIMEFRAME_MS:
        raise ValueError("timeframe must be 5m or 1H")
    step = TIMEFRAME_MS[timeframe]
    prev_time = _integer(previous.get("time"), "previous time")
    cur_time = _integer(current.get("time"), "current time")
    if cur_time != prev_time + step:
        return None
    a_ms = _integer(line.get("a_ms"), "a_ms")
    b_ms = _integer(line.get("b_ms"), "b_ms")
    known_ms = _integer(line.get("known_ms"), "known_ms")
    if a_ms >= b_ms or cur_time < known_ms:
        return None
    touch_limit = line.get("touch_until_ms") if line.get("touch_until_ms") is not None else line.get("retired_ms")
    confirmed_ms = cur_time + step
    if touch_limit is not None and confirmed_ms > _integer(touch_limit, "touch_limit_ms"):
        return None
    a_price = _finite_float(line.get("a_price"), "a_price")
    b_price = _finite_float(line.get("b_price"), "b_price")
    prev_high = _finite_float(previous.get("high"), "previous high")
    prev_close = _finite_float(previous.get("close"), "previous close")
    cur_high = _finite_float(current.get("high"), "current high")
    cur_close = _finite_float(current.get("close"), "current close")
    previous_level = _line_level(a_ms, a_price, b_ms, b_price, prev_time)
    level = _line_level(a_ms, a_price, b_ms, b_price, cur_time)
    if not (prev_close <= previous_level and prev_high < previous_level
            and cur_high > prev_high and cur_high >= level and cur_close <= level):
        return None
    return {
        "event_id": _touch_identity(symbol, a_ms, b_ms, cur_time, timeframe),
        "symbol": symbol,
        "kind": "touch",
        "timeframe": timeframe,
        "confirmed_ms": confirmed_ms,
        "candle_ms": cur_time,
        "level": level,
        "close": cur_close,
        "high": cur_high,
        "a_ms": a_ms,
        "a_price": a_price,
        "b_ms": b_ms,
        "b_price": b_price,
    }


def events(symbol: str, four_hour: Sequence[Mapping[str, Any]], hourly: Sequence[Mapping[str, Any]],
           asof_ms: int, *, include_touches: bool = True) -> list[dict[str, Any]]:
    """Return first 1H close-crossing events for known, active 4H resistance lines.

    A line becomes knowable at the close of its 4H birth bar. A line stops being
    eligible after the close that confirms a 4H break/age-out or publishes its
    replacement (the end close itself is included, matching the research scan).
    To certify the *first* cross, hourly history must include the bar opening one
    hour before birth-close and remain gap-free from there through the candidate.
    Otherwise the line emits no event: a missing earlier close or gap could hide
    an earlier crossing. The line level is evaluated at each 1H bar's open time.
    """
    if not isinstance(symbol, str) or not symbol:
        raise ValueError("symbol must be a non-empty string")
    cutoff = _integer(asof_ms, "asof_ms")
    source = _closed_bars(four_hour, FOUR_HOUR_MS, cutoff)
    chart = _closed_bars(hourly, ONE_HOUR_MS, cutoff)
    if not chart:
        return []
    # A source gap starts a new lifecycle segment. Historical signals before
    # an old gap remain available; each segment's end is separately bounded.
    if not source:
        return []
    lines = _lines_by_contiguous_4h_segment(source, cutoff)
    if not lines:
        return []

    found: list[dict[str, Any]] = []
    hourly_index = {bar.time: i for i, bar in enumerate(chart)}
    for line in lines:
        if line.a.time >= line.b.time:
            continue
        boundary_previous_ms = line.known_ms - ONE_HOUR_MS
        previous_index = hourly_index.get(boundary_previous_ms)
        if previous_index is None:
            # No known previous close at the instant the line becomes visible.
            continue
        touch_emitted = False
        touch_limit_ms = line.touch_until_ms if line.touch_until_ms is not None else line.retired_ms
        for current_index in range(previous_index + 1, len(chart)):
            previous, current = chart[previous_index], chart[current_index]
            if current.time != previous.time + ONE_HOUR_MS:
                # A gap could contain an earlier first cross. Never resume this line.
                break
            candle_ms = current.time
            confirmed_ms = candle_ms + ONE_HOUR_MS
            if candle_ms < line.known_ms:
                previous_index = current_index
                continue
            within_break = line.retired_ms is None or confirmed_ms <= line.retired_ms
            within_touch = touch_limit_ms is None or confirmed_ms <= touch_limit_ms
            if not within_break and not within_touch:
                break
            previous_level = line.level_at_time(previous.time)
            level = line.level_at_time(candle_ms)
            if within_break and previous.close <= previous_level and current.close > level:
                identity = f"trendline-v1.9-4h-to-1h|{symbol}|{line.a.time}|{line.b.time}|{candle_ms}"
                found.append({
                    "event_id": hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24],
                    "symbol": symbol,
                    "kind": "break",
                    "timeframe": "1H",
                    "confirmed_ms": confirmed_ms,
                    "candle_ms": candle_ms,
                    "level": level,
                    "close": current.close,
                    "high": current.high,
                    "a_ms": line.a.time,
                    "a_price": line.a.price,
                    "b_ms": line.b.time,
                    "b_price": line.b.price,
                    # Freeze the local structural floor at the breakout close.
                    # The feed checks this floor against the first +10% rally after confirmation.
                    **_prebreak_meta(chart, current_index),
                })
                break
            if (include_touches and within_touch and not touch_emitted
                    and previous.close <= previous_level
                    and previous.high < previous_level
                    and current.high > previous.high
                    and current.high >= level and current.close <= level):
                found.append({
                    "event_id": _touch_identity(symbol, line.a.time, line.b.time, candle_ms, "1H"),
                    "symbol": symbol,
                    "kind": "touch",
                    "timeframe": "1H",
                    "confirmed_ms": confirmed_ms,
                    "candle_ms": candle_ms,
                    "level": level,
                    "close": current.close,
                    "high": current.high,
                    "a_ms": line.a.time,
                    "a_price": line.a.price,
                    "b_ms": line.b.time,
                    "b_price": line.b.price,
                    **_prebreak_meta(chart, current_index),
                })
                touch_emitted = True
            previous_index = current_index
    return sorted(found, key=lambda event: (event["confirmed_ms"], event["event_id"]))
