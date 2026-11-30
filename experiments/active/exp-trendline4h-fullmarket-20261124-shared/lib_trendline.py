"""Shared quantitative utilities for full-market V1.9 4H trendline studies (Phase 1-4).

Key invariants enforced here:
1. Causal segmented indicators (EMA, Pine ATR) strictly reset across timestamp gaps.
2. Negative-slope trendline extrapolation protects against non-positive levels (lv <= 0).
3. Explicit 4H confirmed break detection requires two consecutive 4H closes above
   level + 0.15 * atr in the same contiguous segment (never confuses line replacement
   or segment truncation with a 4H breakout).
4. Unified initial risk/stop computation strictly from ``confirm_close`` (no next-bar
   open lookahead).
5. Missing BTC 4H cloud state returns False (never defaults to True).
6. NautilusTrader 1.231.0 execution wrapper supports tight-window execution on 5m or 1H
   bars with exact OHLC / OLHC sensitivity for static-bracket trades.
7. Portfolio simulator enforces ``sum(margin) <= equity`` (with parallel legacy mode for
   controlled comparison) and hourly MTM drawdown covers entry/exit boundary hours and
   opening execution costs.
"""
from __future__ import annotations

import math
import sys
import warnings
import zipfile
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from yoyo.monitor import trendline_break_rules as rules

M5_MS = 5 * 60 * 1000
H1_MS = 60 * 60 * 1000
H4_MS = 4 * 60 * 60 * 1000

IS_START_MS = 1583020800000    # 2020-03-01 00:00:00 UTC
OOS_START_MS = 1751328000000   # 2025-07-01 00:00:00 UTC
OOS_END_MS = 1793232000000     # 2026-10-28 00:00:00 UTC (covers through 2026-10-27 23:59:59 UTC)

OKX_MAKER_FEE = 0.0002
OKX_TAKER_FEE = 0.0005


# ---------------------------------------------------------------------------
# Precision & tick helpers
# ---------------------------------------------------------------------------

def infer_tick_and_dec(prices: np.ndarray) -> tuple[float, int]:
    """Infer a clean decimal tick grid compatible with NautilusTrader Price."""
    valid = prices[np.isfinite(prices) & (prices > 0)]
    if len(valid) == 0:
        return 1e-4, 4
    min_px = float(np.min(valid))
    if min_px < 1e-4:
        dec = 8
    elif min_px < 1e-3:
        dec = 7
    elif min_px < 1e-2:
        dec = 6
    elif min_px < 1e-1:
        dec = 5
    elif min_px < 10.0:
        dec = 4
    elif min_px < 100.0:
        dec = 3
    elif min_px < 10000.0:
        dec = 2
    else:
        dec = 1
    tick = float(Decimal(10) ** -dec)
    return tick, dec


def align_tick(val: float, tick: float, dec: int, mode: str = "nearest") -> float:
    q = val / tick
    if mode == "floor":
        return round(math.floor(q + 1e-8) * tick, dec)
    if mode == "ceil":
        return round(math.ceil(q - 1e-8) * tick, dec)
    return round(round(q) * tick, dec)


def snap_ohlc_to_tick(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    tick: float,
    dec: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Round OHLC to the configured tick grid while preserving high >= max(o,c) >= min(o,c) >= low > 0."""
    o2 = np.round(np.round(o / tick) * tick, dec)
    h2 = np.round(np.round(h / tick) * tick, dec)
    l2 = np.round(np.round(l / tick) * tick, dec)
    c2 = np.round(np.round(c / tick) * tick, dec)
    min_pos = tick
    o2 = np.maximum(o2, min_pos)
    c2 = np.maximum(c2, min_pos)
    h2 = np.maximum(h2, np.maximum(o2, c2))
    l2 = np.minimum(l2, np.minimum(o2, c2))
    l2 = np.maximum(l2, min_pos)
    return o2, h2, l2, c2


# ---------------------------------------------------------------------------
# Cleaning & gap auditing
# ---------------------------------------------------------------------------

def strip_trailing_zombie_bars(
    ts: np.ndarray,
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    vol: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]:
    """Strip ONLY trailing contiguous zombie bars (volume == 0 and high == low).

    Intermediate zero-volume bars (exchange maintenance) are preserved untouched.
    """
    n = len(ts)
    if n == 0:
        return ts, o, h, l, c, vol, 0
    end = n
    while end > 0:
        i = end - 1
        if vol[i] == 0.0 and h[i] == l[i]:
            end -= 1
        else:
            break
    stripped = n - end
    if stripped == 0:
        return ts, o, h, l, c, vol, 0
    return ts[:end], o[:end], h[:end], l[:end], c[:end], vol[:end], stripped


def strip_leading_zombie_bars(
    ts: np.ndarray,
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    vol: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]:
    """Strip leading contiguous pre-listing zombie bars (volume == 0 and high == low)."""
    n = len(ts)
    if n == 0:
        return ts, o, h, l, c, vol, 0
    start = 0
    while start < n and vol[start] == 0.0 and h[start] == l[start]:
        start += 1
    if start == 0:
        return ts, o, h, l, c, vol, 0
    return ts[start:], o[start:], h[start:], l[start:], c[start:], vol[start:], start


def drop_long_suspension_zombie_runs(
    ts: np.ndarray,
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    vol: np.ndarray,
    min_run_bars: int = 288,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]:
    """Drop multi-day delisting/suspension flat zombie runs (volume == 0 and high == low).

    Short exchange maintenance pauses (< ``min_run_bars``, default 24h on 5m) are
    preserved untouched so normal historical maintenance bars remain intact.
    """
    n = len(ts)
    if n == 0:
        return ts, o, h, l, c, vol, 0
    flat = (vol == 0.0) & (h == l)
    if not np.any(flat):
        return ts, o, h, l, c, vol, 0
    edges = np.diff(np.r_[0, flat.astype(np.int8), 0])
    starts = np.flatnonzero(edges == 1)
    ends = np.flatnonzero(edges == -1)
    keep = np.ones(n, dtype=bool)
    dropped = 0
    for s, e in zip(starts, ends):
        if (e - s) >= min_run_bars:
            keep[s:e] = False
            dropped += int(e - s)
    if dropped == 0:
        return ts, o, h, l, c, vol, 0
    return ts[keep], o[keep], h[keep], l[keep], c[keep], vol[keep], dropped


def clean_1h_zombie_bars(
    ts: np.ndarray,
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    min_suspension_bars: int = 24,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, int, int, int]:
    """Clean volume-less 1H cohort bars: strip leading/trailing flat bars and >=24h constant suspensions.

    Returns ``(ts, o, h, l, c, stripped_lead, stripped_tail, dropped_suspension)``.
    """
    n = len(ts)
    if n == 0:
        return ts, o, h, l, c, 0, 0, 0

    # 1. Strip trailing flat bars (post-delisting constant-price carry-forward)
    end = n
    while end > 0 and h[end - 1] == l[end - 1]:
        end -= 1
    stripped_tail = n - end

    # 2. Strip leading flat bars (pre-listing carry-forward)
    start = 0
    while start < end and h[start] == l[start]:
        start += 1
    stripped_lead = start

    ts, o, h, l, c = ts[start:end], o[start:end], h[start:end], l[start:end], c[start:end]
    m = len(ts)
    if m == 0:
        return ts, o, h, l, c, stripped_lead, stripped_tail, 0

    # 3. Drop internal constant-price suspension runs >= min_suspension_bars (e.g. AERGO 470h delist-relist)
    flat = (o == h) & (h == l) & (l == c)
    keep = np.ones(m, dtype=bool)
    dropped_susp = 0
    i = 0
    while i < m:
        if flat[i]:
            j = i + 1
            while j < m and flat[j] and c[j] == c[i]:
                j += 1
            if (j - i) >= min_suspension_bars:
                keep[i:j] = False
                dropped_susp += j - i
            i = j
        else:
            i += 1
    if dropped_susp > 0:
        ts, o, h, l, c = ts[keep], o[keep], h[keep], l[keep], c[keep]
    return ts, o, h, l, c, stripped_lead, stripped_tail, dropped_susp


def find_internal_gaps(ts: np.ndarray, step_ms: int) -> list[dict[str, Any]]:
    """Return all internal gaps where ts[i+1] - ts[i] > step_ms."""
    if len(ts) < 2:
        return []
    diffs = np.diff(ts)
    bad = np.flatnonzero(diffs != step_ms)
    gaps: list[dict[str, Any]] = []
    for idx in bad:
        d = int(diffs[idx])
        missing = (d // step_ms) - 1 if d > step_ms else 0
        t0 = int(ts[idx])
        t1 = int(ts[idx + 1])
        gaps.append({
            "gap_start_ms": t0,
            "gap_end_ms": t1,
            "delta_ms": d,
            "missing_bars": int(missing),
        })
    return gaps


def aggregate_bars_strict(
    ts: np.ndarray,
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    vol: np.ndarray,
    src_step_ms: int,
    dst_step_ms: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Strictly aggregate bars requiring ALL expected sub-bars (dst_step_ms // src_step_ms)."""
    ratio = dst_step_ms // src_step_ms
    if len(ts) == 0:
        empty_i = np.empty(0, dtype=np.int64)
        empty_f = np.empty(0, dtype=np.float64)
        return empty_i, empty_f, empty_f, empty_f, empty_f, empty_f
    buckets = (ts // dst_step_ms) * dst_step_ms
    # Input ts is sorted unique, so identical buckets are contiguous
    change = np.flatnonzero(np.diff(buckets) != 0) + 1
    starts = np.r_[0, change]
    ends = np.r_[change, len(ts)]
    counts = ends - starts
    full_mask = counts == ratio
    if not np.any(full_mask):
        empty_i = np.empty(0, dtype=np.int64)
        empty_f = np.empty(0, dtype=np.float64)
        return empty_i, empty_f, empty_f, empty_f, empty_f, empty_f

    f_starts = starts[full_mask]
    f_ends = ends[full_mask]
    # Also verify exact start alignment (first sub-bar opens at bucket boundary)
    aligned = ts[f_starts] == buckets[f_starts]
    f_starts = f_starts[aligned]
    f_ends = f_ends[aligned]
    m = len(f_starts)
    out_ts = buckets[f_starts].astype(np.int64)
    out_o = o[f_starts].astype(np.float64)
    out_c = c[f_ends - 1].astype(np.float64)
    # Vectorized reshape since every selected group has exact length `ratio`
    # Check if all selected rows can be indexed cleanly via broadcasting
    idx_mat = f_starts[:, None] + np.arange(ratio, dtype=np.int64)[None, :]
    out_h = np.max(h[idx_mat], axis=1)
    out_l = np.min(l[idx_mat], axis=1)
    if np.all(np.isnan(vol)):
        out_v = np.full(m, np.nan, dtype=np.float64)
    else:
        out_v = np.sum(vol[idx_mat], axis=1)
    return out_ts, out_o, out_h, out_l, out_c, out_v


# ---------------------------------------------------------------------------
# Causal segmented indicators (reset across gaps!)
# ---------------------------------------------------------------------------

def contiguous_segments(ts: np.ndarray, step_ms: int) -> list[tuple[int, int]]:
    """Return [start, end) slice indices for each gap-free contiguous segment."""
    n = len(ts)
    if n == 0:
        return []
    breaks = np.flatnonzero(np.diff(ts) != step_ms) + 1
    starts = np.r_[0, breaks]
    ends = np.r_[breaks, n]
    return [(int(s), int(e)) for s, e in zip(starts, ends)]


def compute_segmented_ema(ts: np.ndarray, close: np.ndarray, step_ms: int, span: int) -> np.ndarray:
    """Compute EMA(span, adjust=False) resetting cleanly at every timestamp gap."""
    n = len(ts)
    out = np.full(n, np.nan, dtype=np.float64)
    alpha = 2.0 / (span + 1.0)
    one_minus = 1.0 - alpha
    for s, e in contiguous_segments(ts, step_ms):
        if e <= s:
            continue
        val = float(close[s])
        out[s] = val
        for i in range(s + 1, e):
            val = alpha * float(close[i]) + one_minus * val
            out[i] = val
    return out


def compute_segmented_pine_atr(
    ts: np.ndarray,
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    step_ms: int,
    length: int = 14,
) -> np.ndarray:
    """Compute Pine ta.atr(length) resetting cleanly at every timestamp gap."""
    n = len(ts)
    out = np.full(n, np.nan, dtype=np.float64)
    for s, e in contiguous_segments(ts, step_ms):
        seg_len = e - s
        if seg_len < length:
            continue
        h = high[s:e]
        l = low[s:e]
        c = close[s:e]
        prev_c = np.r_[np.nan, c[:-1]]
        tr = np.where(
            np.isnan(prev_c),
            h - l,
            np.maximum(h - l, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c))),
        )
        atr = np.full(seg_len, np.nan, dtype=np.float64)
        atr[length - 1] = float(np.mean(tr[:length]))
        for i in range(length, seg_len):
            atr[i] = atr[i - 1] + (tr[i] - atr[i - 1]) / length
        out[s:e] = atr
    return out


# ---------------------------------------------------------------------------
# V1.9 4H trendlines, confirmed breaks, 4H explicit touch/break/contact events
# ---------------------------------------------------------------------------

def is_4h_confirmed_break(
    line: rules._Line,
    ts4: np.ndarray,
    c4: np.ndarray,
    atr4: np.ndarray,
    idx4_by_close: dict[int, int],
) -> tuple[bool, int | None]:
    """Explicitly certify whether ``line`` retired via a V1.9 2-bar 4H breakout.

    Eliminates false positives from replacement retirement or segment-end truncation.
    """
    if line.retired_ms is None or line.touch_until_ms is not None:
        return False, None
    ret_bar = idx4_by_close.get(int(line.retired_ms))
    if ret_bar is None or ret_bar < 1:
        return False, None
    if int(ts4[ret_bar]) - int(ts4[ret_bar - 1]) != H4_MS:
        return False, None
    if int(ts4[ret_bar - 1]) < int(line.known_ms):
        return False, None
    lv0 = float(line.level_at_time(int(ts4[ret_bar - 1])))
    lv1 = float(line.level_at_time(int(ts4[ret_bar])))
    atr0 = float(atr4[ret_bar - 1])
    atr1 = float(atr4[ret_bar])
    if not (math.isfinite(lv0) and math.isfinite(lv1) and lv0 > 0.0 and lv1 > 0.0):
        return False, None
    if not (math.isfinite(atr0) and math.isfinite(atr1)):
        return False, None
    ok0 = float(c4[ret_bar - 1]) > lv0 + rules.BREAK_BUFFER_ATR * atr0
    ok1 = float(c4[ret_bar]) > lv1 + rules.BREAK_BUFFER_ATR * atr1
    return (ok0 and ok1), (ret_bar if (ok0 and ok1) else None)


def extract_symbol_v19_structures(
    symbol: str,
    pool: str,
    ts1: np.ndarray,
    o1: np.ndarray,
    h1: np.ndarray,
    l1: np.ndarray,
    c1: np.ndarray,
    ts4: np.ndarray,
    o4: np.ndarray,
    h4: np.ndarray,
    l4: np.ndarray,
    c4: np.ndarray,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], np.ndarray]:
    """Extract V1.9 4H lines, 1H break/touch events, and explicit 4H touch/break/contact events.

    Returns (line_rows, ev1_rows, ev4_rows, has_active_line_4h_mask).
    """
    n4 = len(ts4)
    has_active_line_4h = np.zeros(n4, dtype=bool)
    if n4 < 2 * rules.SWING + 1 or len(ts1) == 0:
        return [], [], [], has_active_line_4h

    bars4 = [
        rules._Bar(int(ts4[i]), float(o4[i]), float(h4[i]), float(l4[i]), float(c4[i]))
        for i in range(n4)
    ]
    asof_ms = int(ts4[-1]) + H4_MS
    lines = rules._lines_by_contiguous_4h_segment(bars4, asof_ms)
    if not lines:
        return [], [], [], has_active_line_4h

    atr4 = compute_segmented_pine_atr(ts4, h4, l4, c4, H4_MS, length=14)
    idx4_by_close = {int(ts4[i]) + H4_MS: i for i in range(n4)}

    line_rows: list[dict[str, Any]] = []
    ev4_rows: list[dict[str, Any]] = []

    for line_idx, ln in enumerate(lines):
        if ln.a.time >= ln.b.time:
            continue
        is_brk, ret_bar = is_4h_confirmed_break(ln, ts4, c4, atr4, idx4_by_close)
        line_id = f"{symbol}|{ln.a.time}|{ln.b.time}|{ln.born_ms}"
        line_rows.append({
            "symbol": symbol,
            "pool": pool,
            "line_id": line_id,
            "a_ms": int(ln.a.time),
            "a_price": float(ln.a.price),
            "b_ms": int(ln.b.time),
            "b_price": float(ln.b.price),
            "born_ms": int(ln.born_ms),
            "known_ms": int(ln.known_ms),
            "retired_ms": int(ln.retired_ms) if ln.retired_ms is not None else -1,
            "touch_until_ms": int(ln.touch_until_ms) if ln.touch_until_ms is not None else -1,
            "is_4h_break": bool(is_brk),
            "break_bar_open_ms": int(ts4[ret_bar]) if ret_bar is not None else -1,
            "break_close_ms": int(ts4[ret_bar]) + H4_MS if ret_bar is not None else -1,
            "break_close_px": float(c4[ret_bar]) if ret_bar is not None else np.nan,
            "break_lv": float(ln.level_at_time(int(ts4[ret_bar]))) if ret_bar is not None else np.nan,
            "break_atr": float(atr4[ret_bar]) if ret_bar is not None else np.nan,
        })

        # Walk 4H bars in this line's causal active / touch-eligible window
        limit_ms = ln.touch_until_ms if ln.touch_until_ms is not None else ln.retired_ms
        start_i = int(np.searchsorted(ts4, ln.known_ms, side="left"))
        first_touch_seen = False
        first_contact_seen = False
        for i in range(start_i, n4):
            t = int(ts4[i])
            if i > start_i and int(ts4[i]) - int(ts4[i - 1]) != H4_MS:
                break
            close_ms = t + H4_MS
            if limit_ms is not None and close_ms > limit_ms:
                break
            within_break = ln.retired_ms is None or close_ms <= ln.retired_ms
            lv = float(ln.level_at_time(t))
            if not math.isfinite(lv) or lv <= 0.0:
                break
            if within_break:
                has_active_line_4h[i] = True
            hi = float(h4[i])
            cl = float(c4[i])
            if hi >= lv:
                is_break_close = bool(within_break and cl > lv)
                is_touch_bar = bool(cl <= lv)
                is_2bar = bool(is_brk and ret_bar is not None and i == ret_bar)
                ev4_rows.append({
                    "symbol": symbol,
                    "pool": pool,
                    "line_id": line_id,
                    "candle_ms": t,
                    "confirmed_ms": close_ms,
                    "level": lv,
                    "high": hi,
                    "close": cl,
                    "is_touch": is_touch_bar,
                    "is_first_touch": bool(is_touch_bar and not first_touch_seen),
                    "is_break_close": is_break_close,
                    "is_2bar_break": is_2bar,
                    "is_contact": True,
                    "is_first_contact": bool(not first_contact_seen),
                    "within_break": within_break,
                    "dist_high_pct": (hi / lv - 1.0) * 100.0,
                    "dist_close_pct": (cl / lv - 1.0) * 100.0,
                })
                first_contact_seen = True
                if is_touch_bar:
                    first_touch_seen = True

    # 1H events using official trendline_break_rules.events(), plus lv > 0 guard
    bars4_dicts = [
        {"time": int(ts4[i]), "open": float(o4[i]), "high": float(h4[i]), "low": float(l4[i]), "close": float(c4[i])}
        for i in range(n4)
    ]
    bars1_dicts = [
        {"time": int(ts1[i]), "open": float(o1[i]), "high": float(h1[i]), "low": float(l1[i]), "close": float(c1[i])}
        for i in range(len(ts1))
    ]
    asof_1h = max(asof_ms, int(ts1[-1]) + H1_MS)
    raw_evs1 = rules.events(symbol, bars4_dicts, bars1_dicts, asof_1h, include_touches=True)
    ev1_rows: list[dict[str, Any]] = []
    for e in raw_evs1:
        lv = float(e["level"])
        if not math.isfinite(lv) or lv <= 0.0:
            continue
        ev1_rows.append({
            "event_id": e["event_id"],
            "symbol": symbol,
            "pool": pool,
            "kind": e["kind"],
            "candle_ms": int(e["candle_ms"]),
            "confirmed_ms": int(e["confirmed_ms"]),
            "level": lv,
            "close": float(e["close"]),
            "high": float(e["high"]),
            "a_ms": int(e["a_ms"]),
            "a_price": float(e["a_price"]),
            "b_ms": int(e["b_ms"]),
            "b_price": float(e["b_price"]),
            "prebreak_low": float(e["prebreak_low"]) if e.get("prebreak_low") is not None else np.nan,
        })

    return line_rows, ev1_rows, ev4_rows, has_active_line_4h


# ---------------------------------------------------------------------------
# Unified confirm_close initial risk / stop computation
# ---------------------------------------------------------------------------

def compute_confirm_close_stop(
    side: int,
    confirm_close: float,
    raw_stop: float,
    tick: float,
    dec: int,
    min_stop_frac: float = 0.004,
    max_stop_frac: float = 0.065,
) -> tuple[float, float, float] | None:
    """Compute tick-aligned (entry_px, stop_px, risk) strictly from confirm_close."""
    entry_px = align_tick(float(confirm_close), tick, dec, "nearest")
    if entry_px <= 2 * tick or not math.isfinite(raw_stop):
        return None
    min_dist = max(2.0 * tick, min_stop_frac * entry_px)
    max_dist = max_stop_frac * entry_px
    if side == 1:
        dist = float(np.clip(entry_px - raw_stop, min_dist, max_dist))
        stop_px = align_tick(entry_px - dist, tick, dec, "floor")
        risk = entry_px - stop_px
    else:
        dist = float(np.clip(raw_stop - entry_px, min_dist, max_dist))
        stop_px = align_tick(entry_px + dist, tick, dec, "ceil")
        risk = stop_px - entry_px
    if stop_px <= 0.0 or risk < 2.0 * tick * (1.0 - 1e-7):
        return None
    return entry_px, stop_px, risk


# ---------------------------------------------------------------------------
# Funding rate loader & exact trade funding settlement
# ---------------------------------------------------------------------------

def load_symbol_funding(
    symbol: str,
    monthly_root: Path,
    api_root: Path | Sequence[Path],
) -> tuple[np.ndarray, np.ndarray, set[str]]:
    """Load merged, deduplicated (funding_time_ms, rate) and covered YYYY-MM months for one symbol."""
    rows: dict[int, float] = {}
    covered_months: set[str] = set()
    parse_errors = (OSError, zipfile.BadZipFile, pd.errors.ParserError, KeyError, ValueError, IndexError)

    mdir = monthly_root / symbol
    if mdir.is_dir():
        for zpath in sorted(mdir.glob("*.zip")):
            # <SYM>-fundingRate-YYYY-MM.zip
            parts = zpath.stem.split("-")
            if len(parts) >= 2:
                ym = f"{parts[-2]}-{parts[-1]}"
                if len(ym) == 7 and ym[4] == "-":
                    covered_months.add(ym)
            try:
                with zipfile.ZipFile(zpath) as zf, zf.open(zf.namelist()[0]) as f:
                    df = pd.read_csv(f)
                    t_col = "calc_time" if "calc_time" in df.columns else df.columns[0]
                    r_col = "last_funding_rate" if "last_funding_rate" in df.columns else df.columns[-1]
                    for t, r in zip(df[t_col].to_numpy(np.int64), df[r_col].to_numpy(float)):
                        # Snap ms jitter (e.g. +12ms) to nearest second for clean dedup
                        t_clean = int(round(int(t) / 1000.0) * 1000)
                        if math.isfinite(r):
                            rows[t_clean] = float(r)
            except parse_errors as exc:
                warnings.warn(f"Skipping unreadable funding zip {zpath}: {exc}", stacklevel=2)

    api_roots: list[Path] = [api_root] if isinstance(api_root, Path) else list(api_root)
    for root_dir in api_roots:
        adir = root_dir / symbol
        if not adir.is_dir():
            continue
        for msub in sorted(adir.iterdir()):
            if not msub.is_dir():
                continue
            ym = msub.name
            norm_csv = msub / "normalized" / "binance" / f"{symbol}_funding.csv.gz"
            if not norm_csv.exists():
                continue
            try:
                df = pd.read_csv(norm_csv)
                if len(df) > 0:
                    if len(ym) == 7 and ym[4] == "-":
                        covered_months.add(ym)
                    for t, r in zip(df["funding_time"].to_numpy(np.int64), df["realized_rate"].to_numpy(float)):
                        t_clean = int(round(int(t) / 1000.0) * 1000)
                        if math.isfinite(r):
                            rows[t_clean] = float(r)
            except parse_errors as exc:
                warnings.warn(f"Skipping unreadable funding api csv {norm_csv}: {exc}", stacklevel=2)

    if not rows:
        return np.empty(0, dtype=np.int64), np.empty(0, dtype=np.float64), covered_months
    items = sorted(rows.items())
    times = np.array([k for k, _ in items], dtype=np.int64)
    rates = np.array([v for _, v in items], dtype=np.float64)
    return times, rates, covered_months


def months_spanned(start_ms: int, end_ms: int) -> list[str]:
    """Return all UTC YYYY-MM strings touched by [start_ms, end_ms]."""
    t0 = pd.Timestamp(start_ms, unit="ms", tz="UTC")
    t1 = pd.Timestamp(end_ms, unit="ms", tz="UTC")
    out: list[str] = []
    y, m = t0.year, t0.month
    while (y, m) <= (t1.year, t1.month):
        out.append(f"{y:04d}-{m:02d}")
        m += 1
        if m > 12:
            m = 1
            y += 1
    return out


def compute_trade_real_funding_bp(
    entry_ms: int,
    exit_ms: int,
    side: int,
    times: np.ndarray,
    rates: np.ndarray,
    covered_months: set[str],
) -> tuple[bool, float, int]:
    """Compute exact real funding cost in notional bp paid by a trade over (entry_ms, exit_ms].

    Positive value = cost paid by trader; negative value = funding received by trader.
    Long pays ``+rate``; short pays ``-rate``.
    """
    if len(times) == 0 or exit_ms <= entry_ms:
        return False, float("nan"), 0
    needed = months_spanned(entry_ms, exit_ms)
    if not all(ym in covered_months for ym in needed):
        return False, float("nan"), 0
    # Strict slice (entry_ms, exit_ms]
    lo = int(np.searchsorted(times, entry_ms, side="right"))
    hi = int(np.searchsorted(times, exit_ms, side="right"))
    # Verify data bounds actually span the trade (allow up to 9h tolerance at ends)
    nine_h = 9 * H1_MS
    if times[0] > entry_ms + nine_h or times[-1] < exit_ms - nine_h:
        return False, float("nan"), 0
    if hi > lo + 1 and np.max(np.diff(times[lo:hi])) > nine_h:
        return False, float("nan"), 0
    seg_rates = rates[lo:hi]
    n_events = len(seg_rates)
    # Cost paid by position: side * sum(rate) * 10000
    cost_bp = float(side * np.sum(seg_rates) * 10000.0) if n_events > 0 else 0.0
    return True, cost_bp, n_events


# ---------------------------------------------------------------------------
# Tight-window interval merger for fast exact NautilusTrader execution
# ---------------------------------------------------------------------------

def merge_trade_windows(entries_df: pd.DataFrame) -> list[tuple[int, int, pd.DataFrame]]:
    """Merge overlapping [entry_i, end_i] intervals within a contiguous block.

    Because NautilusTrader uses HEDGING with synthetic unlimited liquidity and
    precomputed features, running each connected interval component separately
    is mathematically identical to running the whole multi-year frame while
    eliminating idle bars.
    """
    if entries_df.empty:
        return []
    df = entries_df.sort_values(["entry_i", "end_i"]).reset_index(drop=True)
    groups: list[tuple[int, int, list[int]]] = []
    cur_lo = int(df["entry_i"].iat[0])
    cur_hi = int(df["end_i"].iat[0])
    cur_rows = [0]
    for idx in range(1, len(df)):
        lo = int(df["entry_i"].iat[idx])
        hi = int(df["end_i"].iat[idx])
        if lo <= cur_hi:
            cur_hi = max(cur_hi, hi)
            cur_rows.append(idx)
        else:
            groups.append((cur_lo, cur_hi, cur_rows))
            cur_lo, cur_hi, cur_rows = lo, hi, [idx]
    groups.append((cur_lo, cur_hi, cur_rows))
    return [(lo, hi, df.iloc[rows].copy()) for lo, hi, rows in groups]


# ---------------------------------------------------------------------------
# Portfolio simulator (strict margin cap vs legacy) & complete Hourly MTM DD
# ---------------------------------------------------------------------------

def apply_friction_bp(
    df: pd.DataFrame,
    *,
    mkt_slip_bp: float = 0.0,
    long_fund_8h_bp: float = 0.0,
    short_fund_8h_bp: float = 0.0,
    use_real_funding: bool = False,
) -> pd.DataFrame:
    """Apply slippage & funding drags to Nautilus trade results.

    Entry is always taker/market -> 1x mkt_slip_bp.
    Exit is maker ONLY when reason == 4 (limit TP); otherwise taker -> 1x mkt_slip_bp.
    """
    d = df.copy()
    exit_is_mkt = (d["reason"].astype(int) != 4).astype(float)
    slip_bp = mkt_slip_bp * (1.0 + exit_is_mkt)

    if use_real_funding:
        fund_bp = d["real_funding_cost_bp"].to_numpy(float)
        fund_bp = np.where(np.isfinite(fund_bp), fund_bp, 0.0)
    else:
        hold_h = d["hold_h"].to_numpy(float)
        n_fund = np.floor(np.maximum(0.0, hold_h) / 8.0)
        fund_bp = np.where(d["side"].to_numpy(int) == 1, n_fund * long_fund_8h_bp, n_fund * short_fund_8h_bp)

    total_drag_bp = slip_bp + fund_bp
    d["slip_bp"] = slip_bp
    d["fund_bp"] = fund_bp
    d["entry_cost_bp"] = (OKX_TAKER_FEE * 10000.0) + mkt_slip_bp
    d["eff_notional_bp"] = d["net_notional_bp"].to_numpy(float) - total_drag_bp
    risk_bp = (d["risk"].to_numpy(float) / d["entry"].to_numpy(float)) * 10000.0
    d["eff_net_r"] = d["net_r"].to_numpy(float) - total_drag_bp / np.maximum(risk_bp, 1.0)
    return d


def sim_portfolio(
    trades_df: pd.DataFrame,
    *,
    mode: str = "risk",
    slots: int = 6,
    long_risk_pct: float = 0.012,
    short_risk_pct: float = 0.012,
    max_slot_notional_x: float = 0.75,
    leverage: float = 3.0,
    max_short_slots: int | None = None,
    burst_cap_per_4h: int | None = None,
    enforce_margin_cap: bool = True,
    init_eq: float = 1000.0,
    period_start_ms: int | None = None,
    period_end_ms: int | None = None,
) -> tuple[dict[str, Any], pd.DataFrame]:
    """Simulate a shared-equity portfolio with optional strict margin constraint (sum(margin) <= equity)."""
    if trades_df.empty:
        return {
            "final_u": init_eq, "mult": 1.0, "cagr_pct": 0.0, "realized_dd_pct": 0.0,
            "calmar": 0.0, "taken": 0, "long_n": 0, "short_n": 0, "win_pct": 0.0,
            "skip_busy": 0, "skip_sym": 0, "skip_margin": 0, "skip_burst": 0, "skip_short": 0,
            "max_margin_util_pct": 0.0, "max_concurrent_open": 0, "yearly": {},
        }, pd.DataFrame()

    t = trades_df.copy()
    if "entry_ms" not in t.columns:
        t["entry_ms"] = t["confirm_close_ms"].astype(np.int64)
    if "exit_ms" not in t.columns:
        t["exit_ms"] = t["entry_ms"] + np.maximum(1, np.round(t["hold_h"].to_numpy(float) * H1_MS).astype(np.int64))
    t["risk_frac"] = t["risk"].to_numpy(float) / t["entry"].to_numpy(float)
    t = t.sort_values(["entry_ms", "symbol", "scenario"]).reset_index(drop=True)

    cash_eq = float(init_eq)
    peak_eq = float(init_eq)
    max_dd_pct = 0.0
    max_margin_util_pct = 0.0
    max_concurrent = 0
    open_pos: list[dict[str, Any]] = []
    taken: list[dict[str, Any]] = []
    skipped_busy = 0
    skipped_sym = 0
    skipped_margin = 0
    skipped_burst = 0
    skipped_short_cap = 0
    yearly_eq: dict[int, float] = {}
    bucket_counts: dict[tuple[int, int], int] = {}

    def settle_until(ts_ms: int) -> None:
        nonlocal cash_eq, peak_eq, max_dd_pct, open_pos
        closing = [p for p in open_pos if p["exit_ms"] <= ts_ms]
        closing.sort(key=lambda x: (x["exit_ms"], x["seq"]))
        for p in closing:
            cash_eq = max(0.0, cash_eq + p["pnl_u"])
            peak_eq = max(peak_eq, cash_eq)
            dd = (peak_eq - cash_eq) / peak_eq * 100.0 if peak_eq > 0 else 100.0
            max_dd_pct = max(max_dd_pct, dd)
            p["eq_after"] = cash_eq
            p["dd_after"] = dd
            yr = int(pd.Timestamp(p["exit_ms"], unit="ms", tz="UTC").year)
            yearly_eq[yr] = cash_eq
        open_pos = [p for p in open_pos if p["exit_ms"] > ts_ms]

    seq = 0
    for r in t.itertuples(index=False):
        em = int(r.entry_ms)
        settle_until(em)
        if cash_eq <= 1.0:
            break
        if len(open_pos) >= slots:
            skipped_busy += 1
            continue
        if any(p["symbol"] == r.symbol for p in open_pos):
            skipped_sym += 1
            continue
        side = int(r.side)
        if (
            max_short_slots is not None
            and side == -1
            and sum(1 for p in open_pos if p["side"] == -1) >= max_short_slots
        ):
            skipped_short_cap += 1
            continue
        if burst_cap_per_4h is not None:
            bkey = (em // H4_MS, side)
            if bucket_counts.get(bkey, 0) >= burst_cap_per_4h:
                skipped_burst += 1
                continue

        if mode == "risk":
            rp = long_risk_pct if side == 1 else short_risk_pct
            if rp <= 0.0:
                continue
            target_notional = (cash_eq * rp) / max(float(r.risk_frac), 1e-4)
            notional = min(target_notional, cash_eq * max_slot_notional_x)
            margin = notional / leverage
        else:
            margin = cash_eq / slots
            notional = margin * leverage

        used_margin = sum(p["margin"] for p in open_pos)
        if enforce_margin_cap and (used_margin + margin > cash_eq + 1e-9):
            skipped_margin += 1
            continue

        if burst_cap_per_4h is not None:
            bkey = (em // H4_MS, side)
            bucket_counts[bkey] = bucket_counts.get(bkey, 0) + 1

        bp = float(getattr(r, "eff_notional_bp", r.net_notional_bp))
        pnl = max(notional * (bp / 10000.0), -margin)
        entry_cost_bp = float(getattr(r, "entry_cost_bp", OKX_TAKER_FEE * 10000.0))
        fund_bp_total = float(getattr(r, "fund_bp", 0.0))

        seq += 1
        rec = {
            "seq": seq,
            "trade_id": r.trade_id,
            "symbol": r.symbol,
            "scenario": r.scenario,
            "side": side,
            "entry_ms": em,
            "exit_ms": int(r.exit_ms),
            "entry": float(r.entry),
            "exit_price": float(r.exit_price),
            "stop": float(r.stop),
            "notional": float(notional),
            "margin": float(margin),
            "entry_cost_u": float(notional * entry_cost_bp / 10000.0),
            "fund_u_total": float(notional * fund_bp_total / 10000.0),
            "pnl_u": float(pnl),
            "eff_net_r": float(getattr(r, "eff_net_r", r.net_r)),
            "reason": int(r.reason),
            "hold_h": float(r.hold_h),
        }
        open_pos.append(rec)
        taken.append(rec)
        cur_util = (used_margin + margin) / max(cash_eq, 1e-9) * 100.0
        max_margin_util_pct = max(max_margin_util_pct, cur_util)
        max_concurrent = max(max_concurrent, len(open_pos))

    settle_until(10**18)
    tdf = pd.DataFrame(taken)
    t0 = period_start_ms if period_start_ms is not None else int(t["entry_ms"].min())
    t1 = period_end_ms if period_end_ms is not None else int(t["exit_ms"].max())
    years = max(0.25, (t1 - t0) / (365.25 * 24 * H1_MS))
    cagr = ((cash_eq / init_eq) ** (1.0 / years) - 1.0) * 100.0 if cash_eq > 0 else -100.0
    calmar = cagr / max(max_dd_pct, 0.1)
    summary = {
        "final_u": round(cash_eq, 2),
        "mult": round(cash_eq / init_eq, 3),
        "cagr_pct": round(cagr, 1),
        "realized_dd_pct": round(max_dd_pct, 2),
        "calmar": round(calmar, 2),
        "taken": len(tdf),
        "long_n": int((tdf["side"] == 1).sum()) if len(tdf) else 0,
        "short_n": int((tdf["side"] == -1).sum()) if len(tdf) else 0,
        "win_pct": round(float((tdf["pnl_u"] > 0).mean() * 100.0), 1) if len(tdf) else 0.0,
        "skip_busy": int(skipped_busy),
        "skip_sym": int(skipped_sym),
        "skip_margin": int(skipped_margin),
        "skip_burst": int(skipped_burst),
        "skip_short": int(skipped_short_cap),
        "max_margin_util_pct": round(max_margin_util_pct, 1),
        "max_concurrent_open": int(max_concurrent),
        "yearly": {int(k): round(float(v), 1) for k, v in sorted(yearly_eq.items())},
    }
    return summary, tdf


def compute_hourly_mtm_dd(
    tdf: pd.DataFrame,
    px_lookup: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]],
    init_eq: float = 1000.0,
    return_curve: bool = False,
) -> dict[str, Any]:
    """Compute complete hourly Mark-to-Market equity & worst intrabar drawdown.

    Fixes all three historical omissions:
    1. Covers the opening hour (including trades that open and close within <= 1 hour).
    2. Covers the closing boundary hour's intrabar adverse excursion before settlement.
    3. Deducts opening taker fee + opening slippage (``entry_cost_u``) and linearly
       accrued funding cost while the trade is open.

    ``px_lookup`` maps ``symbol -> (close_ms_1h, low_1h, high_1h, close_1h)``.
    """
    if tdf.empty:
        return {
            "mtm_close_dd_pct": 0.0,
            "mtm_worst_dd_pct": 0.0,
            "mtm_worst_dt": "",
            "mtm_close_dt": "",
        }

    # Align grid to whole 1H boundaries spanning [floor(min_entry), ceil(max_exit)]
    t_min = (int(tdf["entry_ms"].min()) // H1_MS) * H1_MS
    t_max = ((int(tdf["exit_ms"].max()) + H1_MS - 1) // H1_MS) * H1_MS
    grid = np.arange(t_min, t_max + H1_MS, H1_MS, dtype=np.int64)
    n_grid = len(grid)

    # Realized equity transitions at the first hourly grid tick >= exit_ms
    exit_grid_ms = ((tdf["exit_ms"].to_numpy(np.int64) + H1_MS - 1) // H1_MS) * H1_MS
    exit_idx = np.clip((exit_grid_ms - t_min) // H1_MS, 0, n_grid - 1)
    realized_delta = np.zeros(n_grid, dtype=np.float64)
    np.add.at(realized_delta, exit_idx, tdf["pnl_u"].to_numpy(float))
    realized = init_eq + np.cumsum(realized_delta)

    unreal_close = np.zeros(n_grid, dtype=np.float64)
    # Extra intrabar worst-case drop relative to end-of-hour equity (covers boundary hours!)
    intrabar_drop = np.zeros(n_grid, dtype=np.float64)

    for r in tdf.itertuples(index=False):
        em = int(r.entry_ms)
        xm = int(r.exit_ms)
        side = int(r.side)
        entry = float(r.entry)
        stop = float(r.stop)
        notional = float(r.notional)
        margin = float(r.margin)
        entry_cost_u = float(getattr(r, "entry_cost_u", notional * OKX_TAKER_FEE))
        fund_u_total = float(getattr(r, "fund_u_total", 0.0))
        pnl_u = float(r.pnl_u)

        # At exact entry grid tick (when entry_ms is on an hourly boundary and exit_ms > entry_ms),
        # opening fee/slip is incurred immediately.
        i_entry_floor = int((em - t_min) // H1_MS)
        if 0 <= i_entry_floor < n_grid and em == grid[i_entry_floor] and xm > em:
            unreal_close[i_entry_floor] -= entry_cost_u
            intrabar_drop[i_entry_floor] -= entry_cost_u

        # Strictly open hourly closes: grid_t in (em, xm)
        first_open_t = (em // H1_MS + 1) * H1_MS
        last_open_t = ((xm - 1) // H1_MS) * H1_MS
        cm, lo, hi, cl = px_lookup[str(r.symbol)]

        if first_open_t <= last_open_t:
            i0 = int((first_open_t - t_min) // H1_MS)
            i1 = int((last_open_t - t_min) // H1_MS) + 1
            sub_grid = grid[i0:i1]
            pos = np.searchsorted(cm, sub_grid)
            valid = (pos < len(cm)) & (cm[np.minimum(pos, len(cm) - 1)] == sub_grid)
            if np.any(valid):
                g_idx = i0 + np.flatnonzero(valid)
                p_idx = pos[valid]
                frac_elapsed = np.clip((sub_grid[valid] - em) / max(1.0, float(xm - em)), 0.0, 1.0)
                acc_cost = entry_cost_u + frac_elapsed * fund_u_total
                c_pnl = notional * side * (cl[p_idx] - entry) / entry - acc_cost
                adv_px = np.maximum(lo[p_idx], stop) if side == 1 else np.minimum(hi[p_idx], stop)
                w_pnl = notional * side * (adv_px - entry) / entry - acc_cost
                c_pnl = np.maximum(-margin, c_pnl)
                w_pnl = np.maximum(-margin, np.minimum(w_pnl, c_pnl))
                unreal_close[g_idx] += c_pnl
                intrabar_drop[g_idx] += w_pnl

        # Closing boundary hour: grid_t = ceil(xm / H1_MS) * H1_MS
        # At this grid tick, realized already added pnl_u. During this final hour (before exit),
        # intrabar worst excursion may be worse than final realized pnl_u (e.g., if closed on TP
        # or cloud exit after an adverse dip, or opened and stopped within the same hour).
        close_grid_t = ((xm + H1_MS - 1) // H1_MS) * H1_MS
        ic = int((close_grid_t - t_min) // H1_MS)
        if 0 <= ic < n_grid:
            # Conservative bound: if we look up the closing hour's OHLC, cap adverse excursion at stop
            p = int(np.searchsorted(cm, close_grid_t))
            if p < len(cm) and cm[p] == close_grid_t:
                adv_px = max(float(lo[p]), stop) if side == 1 else min(float(hi[p]), stop)
                bar_worst_pnl = max(-margin, notional * side * (adv_px - entry) / entry - entry_cost_u - fund_u_total)
                extra_adverse = min(0.0, bar_worst_pnl - pnl_u)
                intrabar_drop[ic] += extra_adverse

    eq_close = np.maximum(0.0, realized + unreal_close)
    eq_worst = np.maximum(0.0, realized + intrabar_drop)
    eq_worst = np.minimum(eq_worst, eq_close)

    peak_c = np.maximum(float(init_eq), np.maximum.accumulate(eq_close))
    peak_prev = np.maximum(float(init_eq), np.r_[float(init_eq), peak_c[:-1]])
    dd_c_arr = (peak_c - eq_close) / np.maximum(peak_c, 1e-9) * 100.0
    dd_w_arr = (peak_prev - eq_worst) / np.maximum(peak_prev, 1e-9) * 100.0
    dd_w_arr = np.maximum(dd_w_arr, dd_c_arr)

    ci = int(np.argmax(dd_c_arr))
    wi = int(np.argmax(dd_w_arr))
    res: dict[str, Any] = {
        "mtm_close_dd_pct": round(float(dd_c_arr[ci]), 2),
        "mtm_worst_dd_pct": round(float(dd_w_arr[wi]), 2),
        "mtm_close_dt": pd.Timestamp(int(grid[ci]), unit="ms", tz="UTC").strftime("%Y-%m-%d %H:%M UTC"),
        "mtm_worst_dt": pd.Timestamp(int(grid[wi]), unit="ms", tz="UTC").strftime("%Y-%m-%d %H:%M UTC"),
    }
    if return_curve:
        res["curve"] = pd.DataFrame({
            "ts_ms": grid,
            "realized_eq": realized,
            "mtm_close_eq": eq_close,
            "mtm_worst_eq": eq_worst,
            "dd_close_pct": dd_c_arr,
            "dd_worst_pct": dd_w_arr,
        })
    return res


def compute_5m_mtm_dd(
    tdf: pd.DataFrame,
    px5_lookup: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]],
    init_eq: float = 1000.0,
) -> dict[str, Any]:
    """Compute exact 5-minute Mark-to-Market equity & worst intrabar drawdown.

    Unlike hourly MTM, a position that exits mid-hour stops contributing to
    intrabar adverse excursion immediately at its exact 5m exit timestamp.
    """
    if tdf.empty:
        return {
            "mtm5m_close_dd_pct": 0.0,
            "mtm5m_worst_dd_pct": 0.0,
            "mtm5m_worst_dt": "",
        }
    t_min = int(tdf["entry_ms"].min())
    t_max = int(tdf["exit_ms"].max())
    grid = np.arange(t_min, t_max + M5_MS, M5_MS, dtype=np.int64)
    n_grid = len(grid)

    exit_idx = np.clip((tdf["exit_ms"].to_numpy(np.int64) - t_min) // M5_MS, 0, n_grid - 1)
    r_delta = np.zeros(n_grid, dtype=np.float64)
    np.add.at(r_delta, exit_idx, tdf["pnl_u"].to_numpy(float))
    realized = init_eq + np.cumsum(r_delta)

    unreal_close = np.zeros(n_grid, dtype=np.float64)
    intrabar_drop = np.zeros(n_grid, dtype=np.float64)

    for r in tdf.itertuples(index=False):
        em = int(r.entry_ms)
        xm = int(r.exit_ms)
        side = int(r.side)
        entry = float(r.entry)
        stop = float(r.stop)
        notional = float(r.notional)
        margin = float(r.margin)
        ec = float(getattr(r, "entry_cost_u", notional * OKX_TAKER_FEE))
        fu = float(getattr(r, "fund_u_total", 0.0))
        pnl_u = float(r.pnl_u)

        i0 = int((em - t_min) // M5_MS)
        i1 = int((xm - t_min) // M5_MS)
        if 0 <= i0 < n_grid and xm > em:
            unreal_close[i0] -= ec
            intrabar_drop[i0] -= ec

        cm5, lo5, hi5, cl5 = px5_lookup[str(r.symbol)]
        if i1 > i0 + 1:
            sub_grid = grid[i0 + 1: i1]
            pos = np.searchsorted(cm5, sub_grid)
            valid = (pos < len(cm5)) & (cm5[np.minimum(pos, len(cm5) - 1)] == sub_grid)
            if np.any(valid):
                g_idx = (i0 + 1) + np.flatnonzero(valid)
                p_idx = pos[valid]
                frac = np.clip((sub_grid[valid] - em) / max(1.0, float(xm - em)), 0.0, 1.0)
                acc = ec + frac * fu
                c_pnl = np.maximum(-margin, notional * side * (cl5[p_idx] - entry) / entry - acc)
                adv_px = np.maximum(lo5[p_idx], stop) if side == 1 else np.minimum(hi5[p_idx], stop)
                w_pnl = np.maximum(-margin, np.minimum(c_pnl, notional * side * (adv_px - entry) / entry - acc))
                unreal_close[g_idx] += c_pnl
                intrabar_drop[g_idx] += w_pnl

        if 0 <= i1 < n_grid:
            p = int(np.searchsorted(cm5, xm))
            if p < len(cm5) and cm5[p] == xm:
                adv_px = max(float(lo5[p]), stop) if side == 1 else min(float(hi5[p]), stop)
                bar_worst = max(-margin, notional * side * (adv_px - entry) / entry - ec - fu)
                intrabar_drop[i1] += min(0.0, bar_worst - pnl_u)

    eq_c = np.maximum(0.0, realized + unreal_close)
    eq_w = np.minimum(eq_c, np.maximum(0.0, realized + intrabar_drop))
    peak_c = np.maximum(float(init_eq), np.maximum.accumulate(eq_c))
    peak_prev = np.maximum(float(init_eq), np.r_[float(init_eq), peak_c[:-1]])
    dd_c = (peak_c - eq_c) / np.maximum(peak_c, 1e-9) * 100.0
    dd_w = np.maximum((peak_prev - eq_w) / np.maximum(peak_prev, 1e-9) * 100.0, dd_c)
    wi = int(np.argmax(dd_w))
    return {
        "mtm5m_close_dd_pct": round(float(np.max(dd_c)), 2),
        "mtm5m_worst_dd_pct": round(float(dd_w[wi]), 2),
        "mtm5m_worst_dt": pd.Timestamp(int(grid[wi]), unit="ms", tz="UTC").strftime("%Y-%m-%d %H:%M UTC"),
    }


def paired_cluster_bootstrap_diff_ci(
    sig_df: pd.DataFrame,
    ctrl_df: pd.DataFrame,
    *,
    value_col: str = "net_r",
    group_col: str = "group_id",
    time_col: str = "confirm_close_ms",
    cluster: str = "day",
    n_boot: int = 3000,
    seed: int = 20261124,
) -> dict[str, float | int]:
    """Paired cluster-bootstrap CI and one-sided p-value (H0: excess <= 0).

    Pairs each signal strictly with the mean of its matched controls (``group_col``),
    then resamples UTC day or ISO-week clusters with replacement using the ratio
    estimator ``sum(diff) / sum(n)`` to account for cross-sectional burst correlation
    and multi-day overlapping holds. Also returns equal-cluster-weighted mean.
    """
    nan_out: dict[str, float | int] = {
        "paired_mean": float("nan"),
        "equal_cluster_mean": float("nan"),
        "ci95_lo": float("nan"),
        "ci95_hi": float("nan"),
        "p_one_sided": float("nan"),
        "n_clusters": 0,
    }
    if sig_df.empty or ctrl_df.empty:
        return nan_out

    ctrl_mean = ctrl_df.groupby(group_col)[value_col].mean()
    paired = sig_df[[group_col, time_col, value_col]].merge(
        ctrl_mean.rename("ctrl_val"), on=group_col, how="inner",
    )
    if len(paired) < 2:
        return nan_out

    paired["diff"] = paired[value_col].to_numpy(float) - paired["ctrl_val"].to_numpy(float)
    dt = pd.to_datetime(paired[time_col], unit="ms", utc=True)
    if cluster == "day":
        paired["cid"] = dt.dt.strftime("%Y-%m-%d")
    elif cluster == "week":
        iso = dt.dt.isocalendar()
        paired["cid"] = iso["year"].astype(str) + "-W" + iso["week"].astype(str).str.zfill(2)
    else:
        raise ValueError(f"Unsupported cluster unit: {cluster}")

    grp = paired.groupby("cid")["diff"]
    sums = grp.sum().to_numpy(float)
    cnts = grp.count().to_numpy(float)
    eq_means = (sums / np.maximum(cnts, 1.0))
    n_clusters = len(sums)
    if n_clusters < 2:
        return {
            **nan_out,
            "paired_mean": round(float(paired["diff"].mean()), 4),
            "equal_cluster_mean": round(float(eq_means.mean()), 4),
            "n_clusters": n_clusters,
        }

    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n_clusters, size=(n_boot, n_clusters))
    boot_vals = sums[idx].sum(axis=1) / np.maximum(cnts[idx].sum(axis=1), 1.0)
    lo, hi = np.percentile(boot_vals, [2.5, 97.5])
    p_one = float(np.mean(boot_vals <= 0.0))
    return {
        "paired_mean": round(float(paired["diff"].mean()), 4),
        "equal_cluster_mean": round(float(eq_means.mean()), 4),
        "ci95_lo": round(float(lo), 4),
        "ci95_hi": round(float(hi), 4),
        "p_one_sided": round(p_one, 4),
        "n_clusters": n_clusters,
    }
