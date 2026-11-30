"""1:1 Python port of `OrderSignalV3Engine.swift` ("做单指标-正式版本" Pine v6).

Produces causal closed-bar signals for the alert center:
- `agg_perfect`: 🔥聚多 / 🔥聚空 with 18-line D/W/M VWAP RR >= 3.0 (⭐完美信号)
- `agg`:         🔥聚多 / 🔥聚空 (all 18-line VWAP aggregated signals)
- `spa`:         完美多 / 完美空 (Steven PA 9+1 filtered)
- `real`:        Real多 / Real空 (35m >=5 highlights within 2% after DT confirm)

All intermediate TA kernels (`calc_sar`, `calc_dmi`, `calc_adx_masanakamura`,
`calc_stc_filter`, `calc_qqe`, `calc_ssl`, `calc_covwma`, `calc_kama`, `calc_t3`,
13 sub-signals, Steven PA, DT system, 18-line VWAP) match `OrderSignalV3Engine.swift`
bar-for-bar.
"""
from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Any, Mapping, Optional, Sequence

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

NAN = float("nan")

PERIOD_SECONDS: dict[str, float] = {
    "1m": 60.0,
    "3m": 180.0,
    "5m": 300.0,
    "15m": 900.0,
    "30m": 1800.0,
    "1H": 3600.0,
    "4H": 14400.0,
    "12H": 43200.0,
    "1D": 86400.0,
}

ORDER_V3_SIGNAL_KEYS = ("agg_perfect", "agg", "spa", "real")

ORDER_V3_SIGNAL_LABELS = {
    "agg_perfect": "⭐聚多空(RR≥3)",
    "agg": "🔥聚多空(全部)",
    "spa": "SPA完美多空",
    "real": "Real多空",
}


def _half_away_round(x: float) -> int:
    return int(math.floor(x + 0.5))


def _short_symbol(symbol: str) -> str:
    s = str(symbol or "").upper()
    for suf in ("-USDT-SWAP", "-USD-SWAP", "USDT.P", "USDT"):
        if s.endswith(suf):
            return s[: -len(suf)]
    return s


def _normalize_bars(raw_bars: Sequence[Any]) -> list[tuple[float, float, float, float, float, float]]:
    """Normalize dict or tuple bars into `(time_sec, o, h, l, c, v)` sorted ascending."""
    out: list[tuple[float, float, float, float, float, float]] = []
    for b in raw_bars:
        if isinstance(b, Mapping):
            t_raw = float(b["time"])
            t = t_raw / 1000.0 if t_raw > 1e11 else t_raw
            o = float(b["open"])
            h = float(b["high"])
            l = float(b["low"])
            c = float(b["close"])
            v = float(b.get("volume", 0.0))
        else:
            t_raw = float(b[0])
            t = t_raw / 1000.0 if t_raw > 1e11 else t_raw
            o, h, l, c, v = float(b[1]), float(b[2]), float(b[3]), float(b[4]), float(b[5])
        if all(math.isfinite(x) for x in (t, o, h, l, c, v)) and o > 0 and h > 0 and l > 0 and c > 0:
            out.append((t, o, h, l, c, v))
    out.sort(key=lambda x: x[0])
    return out


def resample_candles(
    bars: Sequence[tuple[float, float, float, float, float, float]],
    bucket_seconds: float,
) -> list[tuple[float, float, float, float, float, float]]:
    """Resample ascending `(time_sec, o, h, l, c, v)` candles matching `OrderSignalV3Engine.resampleCandles`."""
    if not bars or bucket_seconds <= 0:
        return []
    out: list[tuple[float, float, float, float, float, float]] = []
    b0 = bars[0]
    cur_bucket = math.floor(b0[0] / bucket_seconds) * bucket_seconds
    o, h, l, c, v = b0[1], b0[2], b0[3], b0[4], b0[5]
    for b in bars[1:]:
        bk = math.floor(b[0] / bucket_seconds) * bucket_seconds
        if bk != cur_bucket:
            out.append((cur_bucket, o, h, l, c, v))
            cur_bucket = bk
            o, h, l, c, v = b[1], b[2], b[3], b[4], b[5]
        else:
            if b[2] > h:
                h = b[2]
            if b[3] < l:
                l = b[3]
            c = b[4]
            v += b[5]
    out.append((cur_bucket, o, h, l, c, v))
    return out


def _align_series(
    main_times: list[float],
    main_period_sec: float,
    ref_times: list[float],
    ref_period_sec: float,
    values: list[float],
) -> list[float]:
    n = len(main_times)
    m = len(ref_times)
    if n == 0 or m == 0 or m != len(values):
        return [NAN] * n
    mt = np.asarray(main_times, dtype=np.float64) + main_period_sec
    rt = np.asarray(ref_times, dtype=np.float64)
    vals = np.asarray(values, dtype=np.float64)
    step_min = min(ref_period_sec, main_period_sec)
    # Largest j in [0, m-1] such that ref_times[j] + step_min <= target_end (clamped to 0)
    idx = np.searchsorted(rt + step_min, mt, side="right") - 1
    idx = np.maximum(idx, 0)
    ok = rt[idx] <= mt
    return np.where(ok, vals[idx], np.nan).tolist()


# ---------------------------------------------------------------------------
# TA & Math Kernels (NumPy-accelerated, matching Swift `OrderSignalV3Engine` 1:1)
# ---------------------------------------------------------------------------

def _as_finite_f64(src: Sequence[float]) -> np.ndarray:
    """Convert to float64 ndarray where any non-finite value (+/-inf, NaN) becomes NaN."""
    arr = np.asarray(src, dtype=np.float64)
    if arr.size and not np.all(np.isfinite(arr)):
        arr = np.where(np.isfinite(arr), arr, np.nan)
    return arr


def _calc_sma(src: list[float], length: int) -> list[float]:
    n = len(src)
    if length <= 0 or length > n:
        return [NAN] * n
    arr = _as_finite_f64(src)
    out = np.full(n, np.nan, dtype=np.float64)
    if length == 1:
        out[:] = arr
        return out.tolist()
    win = sliding_window_view(arr, length)
    out[length - 1:] = win.mean(axis=1)
    return out.tolist()


def _calc_ema(src: list[float], length: int) -> list[float]:
    n = len(src)
    out = [NAN] * n
    if length <= 0 or n < length:
        return out
    arr = _as_finite_f64(src)
    fin = np.isfinite(arr)
    if not np.any(fin):
        return out
    alpha = 2.0 / (length + 1.0)
    one_m = 1.0 - alpha

    # Fast path when all elements from first finite index onward are finite (99.9% of TA series)
    first_fin = int(np.argmax(fin))
    if np.all(fin[first_fin:]):
        if n - first_fin < length:
            return out
        seed_end = first_fin + length
        ema = float(arr[first_fin:seed_end].mean())
        out[seed_end - 1] = ema
        for i in range(seed_end, n):
            ema = alpha * src[i] + one_m * ema
            out[i] = ema
        return out

    ema = NAN
    seed_sum = 0.0
    seed_cnt = 0
    for i in range(first_fin, n):
        v = src[i]
        if v != v or v == math.inf or v == -math.inf:
            continue
        if ema != ema:
            seed_sum += v
            seed_cnt += 1
            if seed_cnt == length:
                ema = seed_sum / length
                out[i] = ema
        else:
            ema = alpha * v + one_m * ema
            out[i] = ema
    return out


def _calc_rma(src: list[float], length: int) -> list[float]:
    n = len(src)
    out = [NAN] * n
    if length <= 0 or n < length:
        return out
    arr = _as_finite_f64(src)
    fin = np.isfinite(arr)
    if not np.any(fin):
        return out
    alpha = 1.0 / length
    one_m = 1.0 - alpha

    first_fin = int(np.argmax(fin))
    if np.all(fin[first_fin:]):
        if n - first_fin < length:
            return out
        seed_end = first_fin + length
        rma = float(arr[first_fin:seed_end].mean())
        out[seed_end - 1] = rma
        for i in range(seed_end, n):
            rma = alpha * src[i] + one_m * rma
            out[i] = rma
        return out

    rma = NAN
    seed_sum = 0.0
    seed_cnt = 0
    for i in range(first_fin, n):
        v = src[i]
        if v != v or v == math.inf or v == -math.inf:
            continue
        if rma != rma:
            seed_sum += v
            seed_cnt += 1
            if seed_cnt == length:
                rma = seed_sum / length
                out[i] = rma
        else:
            rma = alpha * v + one_m * rma
            out[i] = rma
    return out


def _calc_wma(src: list[float], length: int) -> list[float]:
    n = len(src)
    if length <= 0 or length > n:
        return [NAN] * n
    arr = _as_finite_f64(src)
    out = np.full(n, np.nan, dtype=np.float64)
    if length == 1:
        out[:] = arr
        return out.tolist()
    denom = length * (length + 1) * 0.5
    weights = np.arange(1.0, length + 1.0, dtype=np.float64) / denom
    win = sliding_window_view(arr, length)
    out[length - 1:] = win @ weights
    return out.tolist()


def _calc_hma(src: list[float], length: int) -> list[float]:
    half = max(1, length // 2)
    sq = max(1, _half_away_round(math.sqrt(max(1, length))))
    w1 = _calc_wma(src, half)
    w2 = _calc_wma(src, max(1, length))
    diff = (2.0 * np.asarray(w1, dtype=np.float64) - np.asarray(w2, dtype=np.float64)).tolist()
    return _calc_wma(diff, sq)


def _calc_vwma(src: list[float], volume: list[float], length: int) -> list[float]:
    n = len(src)
    if length <= 0 or length > n:
        return [NAN] * n
    pv = (np.asarray(src, dtype=np.float64) * np.asarray(volume, dtype=np.float64)).tolist()
    spv = np.asarray(_calc_sma(pv, length), dtype=np.float64)
    sv = np.asarray(_calc_sma(volume, length), dtype=np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.where(np.isfinite(spv) & np.isfinite(sv) & (sv > 0.0), spv / sv, np.nan)
    return out.tolist()


def _calc_obv(close: list[float], volume: list[float]) -> list[float]:
    n = len(close)
    if n == 0:
        return []
    c = np.asarray(close, dtype=np.float64)
    v = np.asarray(volume, dtype=np.float64)
    out = np.zeros(n, dtype=np.float64)
    if n > 1:
        d = np.diff(c)
        signed = np.where(d > 0.0, v[1:], np.where(d < 0.0, -v[1:], 0.0))
        out[1:] = np.cumsum(signed)
    return out.tolist()


def _calc_tr(high: list[float], low: list[float], close: list[float]) -> list[float]:
    n = len(high)
    if n == 0:
        return []
    h = np.asarray(high, dtype=np.float64)
    l = np.asarray(low, dtype=np.float64)
    c = np.asarray(close, dtype=np.float64)
    out = np.empty(n, dtype=np.float64)
    out[0] = h[0] - l[0]
    if n > 1:
        pc = c[:-1]
        out[1:] = np.maximum(np.maximum(h[1:] - l[1:], np.abs(h[1:] - pc)), np.abs(l[1:] - pc))
    return out.tolist()


def _calc_rsi(src: list[float], length: int) -> list[float]:
    n = len(src)
    if n == 0:
        return []
    arr = _as_finite_f64(src)
    gains = np.full(n, np.nan, dtype=np.float64)
    losses = np.full(n, np.nan, dtype=np.float64)
    if n > 1:
        d = arr[1:] - arr[:-1]
        valid = np.isfinite(d)
        gains[1:] = np.where(valid, np.where(d > 0.0, d, 0.0), np.nan)
        losses[1:] = np.where(valid, np.where(d < 0.0, -d, 0.0), np.nan)
    ag = np.asarray(_calc_rma(gains.tolist(), length), dtype=np.float64)
    al = np.asarray(_calc_rma(losses.tolist(), length), dtype=np.float64)
    both = np.isfinite(ag) & np.isfinite(al)
    with np.errstate(divide="ignore", invalid="ignore"):
        rsi = np.where(al == 0.0, 100.0, 100.0 - 100.0 / (1.0 + ag / al))
    out = np.where(both, rsi, np.nan)
    return out.tolist()


def _calc_variance(src: list[float], length: int) -> list[float]:
    n = len(src)
    if length <= 0 or length > n:
        return [NAN] * n
    arr = _as_finite_f64(src)
    out = np.full(n, np.nan, dtype=np.float64)
    win = sliding_window_view(arr, length)
    out[length - 1:] = np.var(win, axis=1)
    return out.tolist()


def _calc_stdev(src: list[float], length: int) -> list[float]:
    v = np.asarray(_calc_variance(src, length), dtype=np.float64)
    with np.errstate(invalid="ignore"):
        return np.where(np.isfinite(v), np.sqrt(np.maximum(v, 0.0)), np.nan).tolist()


def _calc_rolling_sum(src: list[float], length: int) -> list[float]:
    n = len(src)
    if length <= 0 or length > n:
        return [NAN] * n
    arr = _as_finite_f64(src)
    out = np.full(n, np.nan, dtype=np.float64)
    if length == 1:
        out[:] = arr
        return out.tolist()
    win = sliding_window_view(arr, length)
    out[length - 1:] = win.sum(axis=1)
    return out.tolist()


def _calc_highest(src: list[float], length: int) -> list[float]:
    n = len(src)
    if length <= 0 or length > n:
        return [NAN] * n
    arr = _as_finite_f64(src)
    out = np.full(n, np.nan, dtype=np.float64)
    if length == 1:
        out[:] = arr
        return out.tolist()
    win = sliding_window_view(arr, length)
    out[length - 1:] = win.max(axis=1)
    return out.tolist()


def _calc_lowest(src: list[float], length: int) -> list[float]:
    n = len(src)
    if length <= 0 or length > n:
        return [NAN] * n
    arr = _as_finite_f64(src)
    out = np.full(n, np.nan, dtype=np.float64)
    if length == 1:
        out[:] = arr
        return out.tolist()
    win = sliding_window_view(arr, length)
    out[length - 1:] = win.min(axis=1)
    return out.tolist()


def _calc_change(src: list[float], length: int = 1) -> list[float]:
    n = len(src)
    if length <= 0 or length >= n:
        return [NAN] * n
    arr = np.asarray(src, dtype=np.float64)
    out = np.full(n, np.nan, dtype=np.float64)
    out[length:] = arr[length:] - arr[:-length]
    return out.tolist()


def _calc_crossover(a: list[float], b: list[float]) -> list[bool]:
    n = min(len(a), len(b))
    if n <= 1:
        return [False] * n
    aa = np.asarray(a[:n], dtype=np.float64)
    bb = np.asarray(b[:n], dtype=np.float64)
    out = np.zeros(n, dtype=bool)
    ok = np.isfinite(aa[1:]) & np.isfinite(bb[1:]) & np.isfinite(aa[:-1]) & np.isfinite(bb[:-1])
    out[1:] = ok & (aa[1:] > bb[1:]) & (aa[:-1] <= bb[:-1])
    return out.tolist()


def _calc_crossunder(a: list[float], b: list[float]) -> list[bool]:
    n = min(len(a), len(b))
    if n <= 1:
        return [False] * n
    aa = np.asarray(a[:n], dtype=np.float64)
    bb = np.asarray(b[:n], dtype=np.float64)
    out = np.zeros(n, dtype=bool)
    ok = np.isfinite(aa[1:]) & np.isfinite(bb[1:]) & np.isfinite(aa[:-1]) & np.isfinite(bb[:-1])
    out[1:] = ok & (aa[1:] < bb[1:]) & (aa[:-1] >= bb[:-1])
    return out.tolist()


def _calc_cross(a: list[float], b: list[float]) -> list[bool]:
    n = min(len(a), len(b))
    if n <= 1:
        return [False] * n
    aa = np.asarray(a[:n], dtype=np.float64)
    bb = np.asarray(b[:n], dtype=np.float64)
    out = np.zeros(n, dtype=bool)
    ok = np.isfinite(aa[1:]) & np.isfinite(bb[1:]) & np.isfinite(aa[:-1]) & np.isfinite(bb[:-1])
    out[1:] = ok & (((aa[1:] > bb[1:]) & (aa[:-1] <= bb[:-1])) | ((aa[1:] < bb[1:]) & (aa[:-1] >= bb[:-1])))
    return out.tolist()


def _calc_bars_since(cond: list[bool]) -> list[int]:
    n = len(cond)
    out = [-1] * n
    last = -1
    for i in range(n):
        if cond[i]:
            last = i
        if last >= 0:
            out[i] = i - last
    return out


def _calc_value_when(cond: list[bool], src: list[float], occurrence: int) -> list[float]:
    n = min(len(cond), len(src))
    out = [NAN] * n
    hist: list[float] = []
    for i in range(n):
        if cond[i]:
            hist.append(src[i])
        if len(hist) > occurrence:
            out[i] = hist[len(hist) - 1 - occurrence]
    return out


def _calc_pivot_high(src: list[float], left: int, right: int) -> list[float]:
    n = len(src)
    out = [NAN] * n
    if left + right >= n:
        return out
    isf = math.isfinite
    for i in range(left + right, n):
        c = i - right
        cv = src[c]
        if not isf(cv):
            continue
        ok = True
        for k in range(c - left, c):
            if src[k] > cv:
                ok = False
                break
        if ok:
            for k in range(c + 1, c + right + 1):
                if src[k] >= cv:
                    ok = False
                    break
        if ok:
            out[i] = cv
    return out


def _calc_pivot_low(src: list[float], left: int, right: int) -> list[float]:
    n = len(src)
    out = [NAN] * n
    if left + right >= n:
        return out
    isf = math.isfinite
    for i in range(left + right, n):
        c = i - right
        cv = src[c]
        if not isf(cv):
            continue
        ok = True
        for k in range(c - left, c):
            if src[k] < cv:
                ok = False
                break
        if ok:
            for k in range(c + 1, c + right + 1):
                if src[k] <= cv:
                    ok = False
                    break
        if ok:
            out[i] = cv
    return out


def _pine_day_of_week(epoch_sec: float) -> int:
    days = int(math.floor(epoch_sec / 86400.0))
    mod = ((days + 4) % 7 + 7) % 7
    return mod + 1


def _calc_sar(high: list[float], low: list[float], start: float, inc: float, max_val: float) -> list[float]:
    n = len(high)
    if n < 2:
        return [NAN] * n
    out = [NAN] * n
    is_long = high[1] >= high[0]
    af = start
    ep = high[1] if is_long else low[1]
    sar = low[0] if is_long else high[0]
    out[1] = sar
    for i in range(2, n):
        sar = sar + af * (ep - sar)
        if is_long:
            sar = min(sar, low[i - 1], low[i - 2])
            if low[i] < sar:
                is_long = False
                sar = ep
                ep = low[i]
                af = start
            elif high[i] > ep:
                ep = high[i]
                af = min(max_val, af + inc)
        else:
            sar = max(sar, high[i - 1], high[i - 2])
            if high[i] > sar:
                is_long = True
                sar = ep
                ep = high[i]
                af = start
            elif low[i] < ep:
                ep = low[i]
                af = min(max_val, af + inc)
        out[i] = sar
    return out


def _calc_dmi(
    high: list[float], low: list[float], close: list[float], di_len: int, adx_smooth: int
) -> tuple[list[float], list[float], list[float]]:
    n = len(high)
    pdm = [NAN] * n
    mdm = [NAN] * n
    for i in range(1, n):
        up = high[i] - high[i - 1]
        dn = low[i - 1] - low[i]
        pdm[i] = up if (up > dn and up > 0) else 0.0
        mdm[i] = dn if (dn > up and dn > 0) else 0.0
    tr_rma = _calc_rma(_calc_tr(high, low, close), di_len)
    p_rma = _calc_rma(pdm, di_len)
    m_rma = _calc_rma(mdm, di_len)
    plus = [NAN] * n
    minus = [NAN] * n
    dx = [NAN] * n
    isf = math.isfinite
    for i in range(n):
        if not (isf(tr_rma[i]) and tr_rma[i] > 0 and isf(p_rma[i]) and isf(m_rma[i])):
            continue
        p = 100.0 * p_rma[i] / tr_rma[i]
        m = 100.0 * m_rma[i] / tr_rma[i]
        plus[i] = p
        minus[i] = m
        s = p + m
        dx[i] = 0.0 if s == 0 else (100.0 * abs(p - m) / s)
    adx = _calc_rma(dx, adx_smooth)
    return plus, minus, adx


def _calc_adx_masanakamura(
    high: list[float], low: list[float], close: list[float], length: int
) -> tuple[list[float], list[float], list[float]]:
    n = len(high)
    len_d = float(max(1, length))
    s_tr = s_p = s_m = 0.0
    dip = [NAN] * n
    dim = [NAN] * n
    dx = [NAN] * n
    for i in range(n):
        pc = close[i - 1] if i > 0 else 0.0
        ph = high[i - 1] if i > 0 else 0.0
        pl = low[i - 1] if i > 0 else 0.0
        tr = max(high[i] - low[i], abs(high[i] - pc), abs(low[i] - pc))
        dm_p = max(high[i] - ph, 0.0) if (high[i] - ph > pl - low[i]) else 0.0
        dm_m = max(pl - low[i], 0.0) if (pl - low[i] > high[i] - ph) else 0.0
        s_tr = s_tr - (s_tr / len_d) + tr
        s_p = s_p - (s_p / len_d) + dm_p
        s_m = s_m - (s_m / len_d) + dm_m
        if s_tr > 0:
            p = s_p / s_tr * 100.0
            m = s_m / s_tr * 100.0
            dip[i] = p
            dim[i] = m
            dx[i] = (abs(p - m) / (p + m) * 100.0) if (p + m) > 0 else 0.0
    return dip, dim, _calc_sma(dx, length)


def _calc_macd(src: list[float], fast: int, slow: int, signal: int) -> tuple[list[float], list[float], list[float]]:
    f = _calc_ema(src, fast)
    s = _calc_ema(src, slow)
    m = [a - b for a, b in zip(f, s)]
    sig = _calc_ema(m, signal)
    h = [a - b for a, b in zip(m, sig)]
    return m, sig, h


def _calc_daily_vwap(hlc3: list[float], volume: list[float], times_sec: list[float]) -> list[float]:
    n = len(hlc3)
    out = [NAN] * n
    cum_v = 0.0
    cum_pv = 0.0
    last_day = -10**9
    for i in range(n):
        day = int(math.floor(times_sec[i] / 86400.0))
        if day != last_day:
            cum_v = 0.0
            cum_pv = 0.0
            last_day = day
        cum_v += volume[i]
        cum_pv += volume[i] * hlc3[i]
        out[i] = (cum_pv / cum_v) if cum_v > 0 else NAN
    return out


def _calc_stc_filter(close: list[float], length: int, fast_len: int, slow_len: int) -> tuple[list[bool], list[bool]]:
    n = len(close)
    fast = _calc_ema(close, fast_len)
    slow = _calc_ema(close, slow_len)
    macd = [a - b for a, b in zip(fast, slow)]
    lo1 = _calc_lowest(macd, length)
    hi1 = _calc_highest(macd, length)
    ccccc = [0.0] * n
    ddd = [0.0] * n
    isf = math.isfinite
    for i in range(n):
        span = hi1[i] - lo1[i]
        if isf(span) and span > 0 and isf(macd[i]):
            ccccc[i] = (macd[i] - lo1[i]) / span * 100.0
        else:
            ccccc[i] = ccccc[i - 1] if i > 0 else 0.0
        ddd[i] = ccccc[i] if i == 0 else ddd[i - 1] + 0.5 * (ccccc[i] - ddd[i - 1])
    lo2 = _calc_lowest(ddd, length)
    hi2 = _calc_highest(ddd, length)
    dddddd = [0.0] * n
    eeeee = [0.0] * n
    for i in range(n):
        span = hi2[i] - lo2[i]
        if isf(span) and span > 0:
            dddddd[i] = (ddd[i] - lo2[i]) / span * 100.0
        else:
            dddddd[i] = dddddd[i - 1] if i > 0 else 0.0
        eeeee[i] = dddddd[i] if i == 0 else eeeee[i - 1] + 0.5 * (dddddd[i] - eeeee[i - 1])
    is_green = [False] * n
    for i in range(1, n):
        is_green[i] = eeeee[i] > eeeee[i - 1]
    fl = [False] * n
    fs = [False] * n
    for i in range(1, n):
        fl[i] = is_green[i] and is_green[i - 1]
        fs[i] = (not is_green[i]) and (not is_green[i - 1])
    return fl, fs


def _calc_qqe(
    high: list[float], low: list[float], length: int, mtf: int, smooth: int, mult: float
) -> tuple[list[bool], list[bool]]:
    n = len(low)
    wilders = length * 2 - 1
    isf = math.isfinite

    def mtf_rsi(src: list[float]) -> list[float]:
        up = [NAN] * n
        dn = [NAN] * n
        for i in range(mtf, n):
            chg = src[i] - src[i - mtf]
            up[i] = chg if chg > 0 else 0.0
            dn[i] = -chg if chg < 0 else 0.0
        ru = _calc_rma(up, length * mtf)
        rd = _calc_rma(dn, length * mtf)
        res = [NAN] * n
        for i in range(n):
            if not (isf(ru[i]) and isf(rd[i])):
                continue
            if rd[i] == 0:
                res[i] = 100.0
            elif ru[i] == 0:
                res[i] = 0.0
            else:
                res[i] = 100.0 - 100.0 / (1.0 + ru[i] / rd[i])
        return res

    up_ema = _calc_ema(mtf_rsi(low), smooth)
    up_atr = [abs(up_ema[i - 1] - up_ema[i]) if (i > 0 and isf(up_ema[i]) and isf(up_ema[i - 1])) else NAN for i in range(n)]
    up_diff = [v * mult for v in _calc_ema(_calc_ema(up_atr, wilders), wilders)]

    dn_ema = _calc_ema(mtf_rsi(high), smooth)
    dn_atr = [abs(dn_ema[i - 1] - dn_ema[i]) if (i > 0 and isf(dn_ema[i]) and isf(dn_ema[i - 1])) else NAN for i in range(n)]
    dn_diff = [v * mult for v in _calc_ema(_calc_ema(dn_atr, wilders), wilders)]

    up_band = [0.0] * n
    dn_band = [0.0] * n
    qqe_up = [False] * n
    qqe_dn = [False] * n
    for i in range(n):
        u_ma = (up_ema[i] - up_diff[i]) if (isf(up_ema[i]) and isf(up_diff[i])) else 0.0
        d_ma = (dn_ema[i] + dn_diff[i]) if (isf(dn_ema[i]) and isf(dn_diff[i])) else 0.0
        if i > 0:
            up_band[i] = max(u_ma, up_band[i - 1]) if (up_ema[i - 1] > up_band[i - 1] and up_ema[i] > up_band[i - 1]) else u_ma
            dn_band[i] = min(d_ma, dn_band[i - 1]) if (dn_ema[i - 1] < dn_band[i - 1] and dn_ema[i] < dn_band[i - 1]) else d_ma
        else:
            up_band[i] = u_ma
            dn_band[i] = d_ma
        if i >= 2:
            qqe_up[i] = dn_ema[i] > dn_band[i - 1] and dn_ema[i - 1] <= dn_band[i - 2]
            qqe_dn[i] = up_ema[i] < up_band[i - 1] and up_ema[i - 1] >= up_band[i - 2]
    return qqe_up, qqe_dn


def _calc_ssl(high: list[float], low: list[float], close: list[float], length: int) -> list[float]:
    n = len(close)
    hh = _calc_hma(high, length)
    ll = _calc_hma(low, length)
    out = [NAN] * n
    hlv = 0
    isf = math.isfinite
    for i in range(n):
        if isf(hh[i]) and close[i] > hh[i]:
            hlv = 1
        elif isf(ll[i]) and close[i] < ll[i]:
            hlv = -1
        out[i] = hh[i] if hlv < 0 else ll[i]
    return out


def _calc_covwma(src: list[float], length: int) -> list[float]:
    n = len(src)
    sd = _calc_stdev(src, length)
    sm = _calc_sma(src, length)
    isf = math.isfinite
    cov = [(sd[i] / sm[i]) if (isf(sd[i]) and isf(sm[i]) and sm[i] != 0) else NAN for i in range(n)]
    cw = [(src[i] * cov[i]) if (isf(cov[i]) and isf(src[i])) else NAN for i in range(n)]
    sum_cw = _calc_rolling_sum(cw, length)
    sum_cov = _calc_rolling_sum(cov, length)
    return [(sum_cw[i] / sum_cov[i]) if (isf(sum_cw[i]) and isf(sum_cov[i]) and sum_cov[i] != 0) else NAN for i in range(n)]


def _calc_range_filter_core(src: list[float], per: int, mult: float) -> tuple[list[float], list[float], list[float], list[float]]:
    n = len(src)
    wper = per * 2 - 1
    abs_diff = [abs(src[i] - src[i - 1]) if i > 0 else NAN for i in range(n)]
    smrng = [v * mult for v in _calc_ema(_calc_ema(abs_diff, per), wper)]
    filt = [0.0] * n
    upw = [0.0] * n
    dnw = [0.0] * n
    isf = math.isfinite
    for i in range(n):
        prev = filt[i - 1] if i > 0 else 0.0
        r = smrng[i] if isf(smrng[i]) else 0.0
        if src[i] > prev:
            filt[i] = prev if (src[i] - r) < prev else (src[i] - r)
        else:
            filt[i] = prev if (src[i] + r) > prev else (src[i] + r)
        if i > 0:
            if filt[i] > filt[i - 1]:
                upw[i] = upw[i - 1] + 1.0
                dnw[i] = 0.0
            elif filt[i] < filt[i - 1]:
                upw[i] = 0.0
                dnw[i] = dnw[i - 1] + 1.0
            else:
                upw[i] = upw[i - 1]
                dnw[i] = dnw[i - 1]
    return smrng, filt, upw, dnw


def _calc_self_powered_kama(close: list[float], length: int) -> list[float]:
    n = len(close)
    abs_chg1 = [abs(close[i] - close[i - 1]) if i > 0 else 0.0 for i in range(n)]
    sum_chg = _calc_rolling_sum(abs_chg1, length)
    out = [NAN] * n
    isf = math.isfinite
    for i in range(n):
        prev = out[i - 1] if (i > 0 and isf(out[i - 1])) else close[i]
        if i >= length and isf(sum_chg[i]) and sum_chg[i] > 0:
            er = abs(close[i] - close[i - length]) / sum_chg[i]
            per = (er ** (1.0 / er)) if er > 1e-9 else 0.0
            clamped = min(1.0, max(0.0, per)) if isf(per) else 0.0
            out[i] = clamped * close[i] + (1.0 - clamped) * prev
        else:
            out[i] = prev
    return out


def _calc_t3(src: list[float], length: int, a1: float) -> list[float]:
    e1 = _calc_ema(src, length)
    e2 = _calc_ema(e1, length)
    e3 = _calc_ema(e2, length)
    e4 = _calc_ema(e3, length)
    e5 = _calc_ema(e4, length)
    e6 = _calc_ema(e5, length)
    a2 = a1 * a1
    a3 = a2 * a1
    c1 = -a3
    c2 = 3.0 * a2 + 3.0 * a3
    c3 = -6.0 * a2 - 3.0 * a1 - 3.0 * a3
    c4 = 1.0 + 3.0 * a1 + a3 + 3.0 * a2
    return [c1 * e6[i] + c2 * e5[i] + c3 * e4[i] + c4 * e3[i] for i in range(len(src))]


# ---------------------------------------------------------------------------
# 13 Sub-Signals
# ---------------------------------------------------------------------------

def _calc_quatro_sma(close: list[float], volume: list[float]) -> tuple[list[bool], list[bool]]:
    n = len(close)
    vol_sma = _calc_sma(volume, 40)
    sma1 = _calc_sma(close, 4)
    sma2 = _calc_sma(close, 16)
    sma3 = _calc_sma(close, 32)
    sma_long = _calc_sma(close, 200)
    l_out = [False] * n
    s_out = [False] * n
    in_l = False
    in_s = False
    isf = math.isfinite
    for i in range(n):
        vol_cond = isf(vol_sma[i]) and volume[i] > vol_sma[i] * 2.5
        bull = sma1[i] > sma2[i] and sma2[i] > sma3[i]
        bear = sma1[i] < sma2[i] and sma2[i] < sma3[i]
        l_cond = bull and close[i] > sma_long[i] and vol_cond
        s_cond = bear and close[i] < sma_long[i] and vol_cond
        l_sig = l_cond and (not in_l) and (not in_s)
        s_sig = s_cond and (not in_l) and (not in_s)
        if l_sig:
            in_l, in_s = True, False
        if s_sig:
            in_l, in_s = False, True
        if bear and close[i] > sma_long[i] and in_l:
            in_l = False
        if bull and close[i] < sma_long[i] and in_s:
            in_s = False
        l_out[i] = l_sig
        s_out[i] = s_sig
    return l_out, s_out


def _calc_wizard(
    open_: list[float], high: list[float], low: list[float], close: list[float],
    volume: list[float], hlc3: list[float], times_ms: list[float],
) -> tuple[list[bool], list[bool]]:
    n = len(close)
    isf = math.isfinite
    di_p, di_m, adx = _calc_dmi(high, low, close, 18, 18)
    rsi3 = _calc_rsi(low, 35)
    hlc3_chg = _calc_change(hlc3, 1)
    mfi_up = _calc_rolling_sum([volume[i] * hlc3[i] if (isf(hlc3_chg[i]) and hlc3_chg[i] > 0) else 0.0 for i in range(n)], 58)
    mfi_dn = _calc_rolling_sum([volume[i] * hlc3[i] if (isf(hlc3_chg[i]) and hlc3_chg[i] < 0) else 0.0 for i in range(n)], 58)
    psar = _calc_sar(high, low, 0.007, 0.018, 0.05)
    lo13 = _calc_lowest(low, 13)
    hi13 = _calc_highest(high, 13)
    basis13 = [(hi13[i] + lo13[i]) * 0.5 for i in range(n)]
    rsi1 = _calc_hma(_calc_rsi(close, 56), 40)
    rsi2 = [v - 50.0 for v in rsi1]
    ema_rsi2 = _calc_ema(rsi2, 9)
    ema_ema_rsi2 = _calc_ema(ema_rsi2, 9)
    dema1 = [2.0 * ema_rsi2[i] - ema_ema_rsi2[i] for i in range(n)]
    obv = _calc_obv(close, volume)
    e1_obv = _calc_ema(obv, 30)
    e2_obv = _calc_ema(obv, 12)
    vwma72 = _calc_vwma(close, volume, 72)

    var22 = [v * 3.0 for v in _calc_variance(close, 22)]
    sma22 = _calc_sma(close, 22)
    cma = [0.0] * n
    cts = [0.0] * n
    for i in range(n):
        prev_cma = cma[i - 1] if i > 0 else 0.0
        prev_cts = cts[i - 1] if i > 0 else 0.0
        d1 = (sma22[i] - prev_cma) if isf(sma22[i]) else 0.0
        d2 = close[i] - prev_cts
        secma = d1 * d1
        sects = d2 * d2
        ka = (1.0 - var22[i] / secma) if (isf(var22[i]) and var22[i] < secma and secma > 0) else 0.0
        kb = (1.0 - var22[i] / sects) if (isf(var22[i]) and var22[i] < sects and sects > 0) else 0.0
        base_cma = cma[i - 1] if (i > 0 and isf(cma[i - 1])) else close[i]
        base_cts = cts[i - 1] if (i > 0 and isf(cts[i - 1])) else close[i]
        cma[i] = (ka * sma22[i] + (1.0 - ka) * base_cma) if isf(sma22[i]) else base_cma
        cts[i] = kb * close[i] + (1.0 - kb) * base_cts

    ha_o = [NAN] * n
    ha_h = [NAN] * n
    ha_l = [NAN] * n
    ha_c = [NAN] * n
    for i in range(n):
        ha_c[i] = (open_[i] + high[i] + low[i] + close[i]) * 0.25
        ha_o[i] = ((open_[i] + close[i]) * 0.5) if i == 0 else ((ha_o[i - 1] + ha_c[i - 1]) * 0.5)
        ha_h[i] = max(high[i], ha_o[i], ha_c[i])
        ha_l[i] = min(low[i], ha_o[i], ha_c[i])
    fast_ema = _calc_ema(ha_c, 10)
    med_ema = _calc_ema(ha_c, 120)
    pac_c = _calc_ema(ha_c, 6)
    pac_l = _calc_ema(ha_l, 6)
    pac_u = _calc_ema(ha_h, 6)
    bs_below_pac = _calc_bars_since([ha_c[i] < pac_c[i] for i in range(n)])
    bs_above_pac = _calc_bars_since([ha_c[i] > pac_c[i] for i in range(n)])

    long_cond = [False] * n
    short_cond = [False] * n
    trade_dir = 0
    for i in range(n):
        l_adx = di_p[i] > di_m[i] and adx[i] > 7.0
        s_adx = di_p[i] < di_m[i] and adx[i] > 7.0
        l_rsi = isf(rsi3[i]) and rsi3[i] < 70.0
        s_rsi = isf(rsi3[i]) and rsi3[i] > 30.0
        if mfi_dn[i] == 0:
            mf = 100.0
        elif mfi_up[i] == 0:
            mf = 0.0
        else:
            mf = 100.0 - 100.0 / (1.0 + mfi_up[i] / mfi_dn[i])
        mfi_val = (mf - 50.0) * 3.0
        l_mfi = mfi_val > 10.0
        s_mfi = mfi_val < -10.0

        src0 = hlc3[i - 1] if i >= 1 else NAN
        src0_lag = hlc3[i - 23] if i >= 23 else NAN
        jsa = (src0 + src0_lag) * 0.5
        l_jma = isf(src0) and isf(jsa) and src0 > jsa
        s_jma = isf(src0) and isf(jsa) and src0 < jsa

        l_sar = isf(psar[i]) and psar[i] < close[i]
        s_sar = isf(psar[i]) and psar[i] >= close[i]

        orange = basis13[i - 12] if i >= 12 else NAN
        purple = basis13[i - 1] if i >= 1 else NAN
        l_ind = purple > orange
        s_ind = purple < orange

        ml1 = i >= 1 and (e1_obv[i] > e1_obv[i - 1] or e2_obv[i] > e2_obv[i - 1])
        ms1 = i >= 1 and (e1_obv[i] < e1_obv[i - 1] or e2_obv[i] < e2_obv[i - 1])
        l_mom = ml1 and dema1[i] > 0
        s_mom = ms1 and dema1[i] < 0

        ma_spd = ((vwma72[i] / vwma72[i - 1] - 1.0) * 100.0) if (i >= 1 and isf(vwma72[i]) and isf(vwma72[i - 1]) and vwma72[i - 1] != 0) else 0.0
        l_sma = ma_spd > 0
        s_sma = ma_spd < 0
        l_rng = cts[i] > cma[i]
        s_rng = cts[i] < cma[i]

        if fast_ema[i] > med_ema[i] and pac_l[i] > med_ema[i]:
            trend_dir = 1
        elif fast_ema[i] < med_ema[i] and pac_u[i] < med_ema[i]:
            trend_dir = -1
        else:
            trend_dir = 0
        pac_exit_u = ha_o[i] < pac_u[i] and ha_c[i] > pac_u[i] and 0 <= bs_below_pac[i] <= 5
        pac_exit_l = ha_o[i] > pac_l[i] and ha_c[i] < pac_l[i] and 0 <= bs_above_pac[i] <= 5
        prev_td = trade_dir
        if trade_dir == 1 and ha_c[i] < pac_c[i]:
            trade_dir = 0
        elif trade_dir == -1 and ha_c[i] > pac_c[i]:
            trade_dir = 0
        elif trade_dir == 0 and trend_dir == 1 and pac_exit_u:
            trade_dir = 1
        elif trade_dir == 0 and trend_dir == -1 and pac_exit_l:
            trade_dir = -1

        l_scalp = prev_td == 0 and trade_dir == 1
        s_scalp = prev_td == 0 and trade_dir == -1
        l_basic = l_adx and l_rsi and l_mfi and l_jma and l_sar and l_ind and l_mom and l_sma and l_rng
        s_basic = s_adx and s_rsi and s_mfi and s_jma and s_sar and s_ind and s_mom and s_sma and s_rng
        long_cond[i] = l_basic or (l_scalp and l_adx)
        short_cond[i] = s_basic or (s_scalp and s_adx)

    l_out = [False] * n
    s_out = [False] * n
    cond_ini_l = 0
    cond_ini_s = 0
    sum_l = sum_s = pos_price = 0.0
    n_longs = n_shorts = 0
    last_long_t = last_short_t = NAN
    last_long_tp_t = last_short_tp_t = NAN
    last_open_l = last_open_s = NAN
    for i in range(1, n):
        prev_l = cond_ini_l
        prev_s = cond_ini_s
        if long_cond[i - 1]:
            cond_ini_l = cond_ini_s = 1
        elif short_cond[i - 1]:
            cond_ini_l = cond_ini_s = -1

        l_sig = long_cond[i - 1] and prev_l == -1
        s_sig = short_cond[i - 1] and prev_s == 1
        l_out[i] = l_sig
        s_out[i] = s_sig

        if l_sig:
            last_open_l = close[i - 1]
            last_long_t = times_ms[i]
        if s_sig:
            last_open_s = close[i - 1]
            last_short_t = times_ms[i]
        in_long = isf(last_long_t) and ((not isf(last_short_t)) or last_long_t > last_short_t)
        in_short = isf(last_short_t) and ((not isf(last_long_t)) or last_short_t > last_long_t)

        if l_sig:
            n_longs += 1
            n_shorts = 0
            sum_l += last_open_l if isf(last_open_l) else 0.0
            sum_s = 0.0
        if s_sig:
            n_longs = 0
            n_shorts += 1
            sum_s += last_open_s if isf(last_open_s) else 0.0
            sum_l = 0.0
        if l_sig and n_longs > 0:
            pos_price = sum_l / n_longs
        elif s_sig and n_shorts > 0:
            pos_price = sum_s / n_shorts

        tp_l = ((1.1 / n_longs) if n_longs > 1 else 1.1) / 100.0
        tp_s = ((1.1 / n_shorts) if n_shorts > 1 else 1.1) / 100.0
        l_tp = pos_price > 0 and high[i] > pos_price * (1.0 + tp_l) and in_long
        s_tp = pos_price > 0 and low[i] < pos_price * (1.0 - tp_s) and in_short
        prev_l_tp_t = last_long_tp_t if isf(last_long_tp_t) else 0.0
        prev_s_tp_t = last_short_tp_t if isf(last_short_tp_t) else 0.0
        if l_tp:
            last_long_tp_t = times_ms[i]
        if s_tp:
            last_short_tp_t = times_ms[i]
        if l_tp and isf(last_long_t) and last_long_t > prev_l_tp_t:
            cond_ini_l = -1
            sum_l = 0.0
            n_longs = 0
        if s_tp and isf(last_short_t) and last_short_t > prev_s_tp_t:
            cond_ini_s = 1
            sum_s = 0.0
            n_shorts = 0
    return l_out, s_out


def _calc_pyramid(
    close: list[float], volume: list[float],
    di_plus_m: list[float], di_minus_m: list[float], adx_m: list[float],
) -> tuple[list[bool], list[bool]]:
    n = len(close)
    isf = math.isfinite
    rsi3 = _calc_rsi(close, 29)
    ma_vol = _calc_sma(volume, 54)
    var30 = [v * 0.5 for v in _calc_variance(close, 30)]
    sma30 = _calc_sma(close, 30)
    cma = [0.0] * n
    cts = [0.0] * n
    for i in range(n):
        p_cma = cma[i - 1] if i > 0 else 0.0
        p_cts = cts[i - 1] if i > 0 else 0.0
        d1 = (sma30[i] - p_cma) if isf(sma30[i]) else 0.0
        d2 = close[i] - p_cts
        s1 = d1 * d1
        s2 = d2 * d2
        ka = (1.0 - var30[i] / s1) if (isf(var30[i]) and var30[i] < s1 and s1 > 0) else 0.0
        kb = (1.0 - var30[i] / s2) if (isf(var30[i]) and var30[i] < s2 and s2 > 0) else 0.0
        b1 = cma[i - 1] if (i > 0 and isf(cma[i - 1])) else close[i]
        b2 = cts[i - 1] if (i > 0 and isf(cts[i - 1])) else close[i]
        cma[i] = (ka * sma30[i] + (1.0 - ka) * b1) if isf(sma30[i]) else b1
        cts[i] = kb * close[i] + (1.0 - kb) * b2
    ma5 = _calc_sma(close, 5)
    ma12 = _calc_wma(close, 11)
    ma26 = _calc_wma(close, 27)
    src2 = [ma12[i] - ma26[i] for i in range(n)]
    matr = _calc_wma(src2, 17)
    l_out = [False] * n
    s_out = [False] * n
    for i in range(n):
        vol_ok = isf(ma_vol[i]) and volume[i] > 1.2 * ma_vol[i]
        l_out[i] = di_plus_m[i] > di_minus_m[i] and adx_m[i] > 14.0 and rsi3[i] < 70.0 and vol_ok and cts[i] > cma[i] and ma5[i] > sma30[i] and src2[i] > matr[i]
        s_out[i] = di_plus_m[i] < di_minus_m[i] and adx_m[i] > 14.0 and rsi3[i] > 30.0 and vol_ok and cma[i] > cts[i] and ma5[i] < sma30[i] and src2[i] < matr[i]
    return l_out, s_out


def _calc_range_filter_signal(close: list[float], per: int, mult: float) -> tuple[list[bool], list[bool]]:
    n = len(close)
    _, filt, upw, dnw = _calc_range_filter_core(close, per, mult)
    l_out = [False] * n
    s_out = [False] * n
    cond_ini = 0
    for i in range(1, n):
        rf = close[i] != close[i - 1]
        l_cond = close[i] > filt[i] and rf and upw[i] > 0
        s_cond = close[i] < filt[i] and rf and dnw[i] > 0
        prev = cond_ini
        if l_cond:
            cond_ini = 1
        elif s_cond:
            cond_ini = -1
        l_out[i] = l_cond and prev == -1
        s_out[i] = s_cond and prev == 1
    return l_out, s_out


def _calc_monster(close: list[float], rsi_global: list[float]) -> tuple[list[bool], list[bool]]:
    n = len(close)
    pkama = _calc_self_powered_kama(close, 40)
    sma200 = _calc_sma(close, 200)
    l_out = [False] * n
    s_out = [False] * n
    last_bar = -1000
    isf = math.isfinite
    for i in range(1, n):
        can_enter = (i - last_bar) >= 3
        bull = isf(pkama[i]) and isf(pkama[i - 1]) and pkama[i] > pkama[i - 1]
        bear = isf(pkama[i]) and isf(pkama[i - 1]) and pkama[i] < pkama[i - 1]
        l_sig = rsi_global[i] > 70.0 and close[i] > sma200[i] and bull and can_enter
        s_sig = rsi_global[i] < 30.0 and close[i] < sma200[i] and bear and can_enter
        if l_sig or s_sig:
            last_bar = i
        l_out[i] = l_sig
        s_out[i] = s_sig
    return l_out, s_out


def _calc_ut_bot(
    high: list[float], low: list[float], close: list[float], volume: list[float],
    rsi_global: list[float], ema60m: list[float],
) -> tuple[list[bool], list[bool]]:
    n = len(close)
    isf = math.isfinite
    atr10 = _calc_rma(_calc_tr(high, low, close), 10)
    ema100 = _calc_ema(close, 100)
    vol_ma20 = _calc_sma(volume, 20)
    trail = [0.0] * n
    for i in range(n):
        n_loss = 3.0 * atr10[i] if isf(atr10[i]) else 0.0
        prev = trail[i - 1] if i > 0 else 0.0
        prev_src = close[i - 1] if i > 0 else close[i]
        if close[i] > prev and prev_src > prev:
            trail[i] = max(prev, close[i] - n_loss)
        elif close[i] < prev and prev_src < prev:
            trail[i] = min(prev, close[i] + n_loss)
        else:
            trail[i] = (close[i] - n_loss) if close[i] > prev else (close[i] + n_loss)
    cross_up = _calc_crossover(close, trail)
    cross_dn = _calc_crossunder(trail, close)
    l_out = [False] * n
    s_out = [False] * n
    for i in range(n):
        rsi_ok = 30.0 < rsi_global[i] < 70.0
        vol_ok = isf(vol_ma20[i]) and volume[i] > vol_ma20[i]
        l_out[i] = close[i] > ema100[i] and close[i] > trail[i] and close[i] > ema60m[i] and cross_up[i] and rsi_ok and vol_ok
        s_out[i] = close[i] < ema100[i] and close[i] < trail[i] and close[i] < ema60m[i] and cross_dn[i] and rsi_ok and vol_ok
    return l_out, s_out


def _calc_gua_shu(
    close: list[float], ssl_box: list[float], qqe_up: list[bool], qqe_dn: list[bool],
    force_up: list[bool], force_dn: list[bool], adx_box: list[float], dow: list[int],
    cross_up_bl: list[bool], cross_dn_bh: list[bool],
) -> tuple[list[bool], list[bool]]:
    n = len(close)
    isf = math.isfinite
    l_out = [False] * n
    s_out = [False] * n
    for i in range(n):
        wk_ok = (dow[i] != 5 and dow[i] != 6) or (isf(adx_box[i]) and adx_box[i] > 50.0)
        l_out[i] = (close[i] > ssl_box[i] and qqe_up[i] and (not force_dn[i]) and wk_ok) or (close[i] > ssl_box[i] and cross_up_bl[i])
        s_out[i] = (close[i] < ssl_box[i] and qqe_dn[i] and (not force_up[i]) and wk_ok) or (close[i] < ssl_box[i] and cross_dn_bh[i])
    return l_out, s_out


def _calc_crude(open_: list[float], high: list[float], low: list[float], close: list[float]) -> tuple[list[bool], list[bool]]:
    n = len(close)
    sma70 = _calc_sma(close, 70)
    close_lag1 = [NAN] + close[:-1]
    low_lag1 = [NAN] + low[:-1]
    cu = _calc_crossover(close_lag1, sma70)
    cd = _calc_crossunder(low_lag1, sma70)
    l_out = [False] * n
    s_out = [False] * n
    for i in range(1, n):
        l_out[i] = cu[i] and close[i - 1] > open_[i - 1] and high[i] > high[i - 1] and open_[i] < close[i]
        s_out[i] = cd[i] and close[i - 1] < open_[i - 1] and low[i] < low[i - 1] and open_[i] > close[i]
    return l_out, s_out


def _calc_eth_modify(
    high: list[float], low: list[float], close: list[float],
    volume: list[float], hlc3: list[float], hl2: list[float],
) -> tuple[list[bool], list[bool]]:
    n = len(close)
    isf = math.isfinite
    t3v1 = _calc_t3(hlc3, 3, 0.1)
    t3v2 = _calc_t3(hl2, 3, 0.1)
    sr1, f1, up1, dn1 = _calc_range_filter_core(hlc3, 28, 2.8)
    _, _, up2, dn2 = _calc_range_filter_core(hl2, 28, 2.8)
    di_p, di_m, adx = _calc_dmi(high, low, close, 9, 9)
    sar = _calc_sar(high, low, 0.22, 0.2, 0.12)
    rsi = _calc_rsi(hlc3, 13)
    _, _, hist = _calc_macd(hlc3, 3, 16, 8)
    vol_sma30 = _calc_sma(volume, 30)

    l_cond = [False] * n
    s_cond = [False] * n
    for i in range(1, n):
        hband = f1[i] + sr1[i]
        lband = f1[i] - sr1[i]
        t3_up = (t3v1[i] > t3v1[i - 1]) or (t3v2[i] > t3v2[i - 1])
        t3_dn = (t3v1[i] < t3v1[i - 1]) or (t3v2[i] < t3v2[i - 1])
        vol_ok = isf(vol_sma30[i]) and volume[i] > vol_sma30[i] * 0.5
        l_cond[i] = ((high[i] > hband and up1[i] > 0) or (high[i] > hband and up2[i] > 0)) and (di_p[i] > di_m[i] and adx[i] > 10.0) and (sar[i] < close[i]) and t3_up and (rsi[i] > 52.0) and (hist[i] > 0) and vol_ok
        s_cond[i] = ((low[i] < lband and dn1[i] > 0) or (low[i] < lband and dn2[i] > 0)) and (di_p[i] < di_m[i] and adx[i] > 10.0) and (sar[i] > close[i]) and t3_dn and (rsi[i] < 52.0) and (hist[i] < 0) and vol_ok

    l_out = [False] * n
    s_out = [False] * n
    cond_ini_l = cond_ini_s = 0
    for i in range(1, n):
        pl, ps = cond_ini_l, cond_ini_s
        if l_cond[i - 1]:
            cond_ini_l = cond_ini_s = 1
        elif s_cond[i - 1]:
            cond_ini_l = cond_ini_s = -1
        l_out[i] = l_cond[i - 1] and pl == -1
        s_out[i] = s_cond[i - 1] and ps == 1
    return l_out, s_out


def _calc_u_algo(high: list[float], low: list[float], close: list[float], hl2: list[float]) -> tuple[list[bool], list[bool]]:
    n = len(close)
    isf = math.isfinite
    atr = _calc_rma(_calc_tr(high, low, close), 14)
    up = [NAN] * n
    dn = [NAN] * n
    trend = [1] * n
    l_out = [False] * n
    s_out = [False] * n
    pos = 0
    entry_l = entry_s = NAN
    sl_pct = 0.02
    for i in range(n):
        a = atr[i] if isf(atr[i]) else 0.0
        raw_up = hl2[i] - 2.0 * a
        raw_dn = hl2[i] + 2.0 * a
        up1 = up[i - 1] if (i > 0 and isf(up[i - 1])) else raw_up
        dn1 = dn[i - 1] if (i > 0 and isf(dn[i - 1])) else raw_dn
        up[i] = max(raw_up, up1) if (i > 0 and close[i - 1] > up1) else raw_up
        dn[i] = min(raw_dn, dn1) if (i > 0 and close[i - 1] < dn1) else raw_dn
        prev_t = trend[i - 1] if i > 0 else 1
        if prev_t == -1 and close[i] > dn1:
            trend[i] = 1
        elif prev_t == 1 and close[i] < up1:
            trend[i] = -1
        else:
            trend[i] = prev_t
        buy_sig = trend[i] == 1 and prev_t == -1
        sell_sig = trend[i] == -1 and prev_t == 1
        prev_pos = pos
        if buy_sig:
            pos = 1
        elif sell_sig:
            pos = -1
        l_cond = buy_sig and prev_pos != 1
        s_cond = sell_sig and prev_pos != -1
        l_out[i] = l_cond
        s_out[i] = s_cond
        if l_cond:
            entry_l = close[i]
        if s_cond:
            entry_s = close[i]
        l_sl = isf(entry_l) and low[i] < entry_l * (1.0 - sl_pct) and prev_pos == 1
        s_sl = isf(entry_s) and high[i] > entry_s * (1.0 + sl_pct) and prev_pos == -1
        l_tp = isf(entry_l) and high[i] > entry_l * (1.0 + sl_pct * 3.0) and prev_pos == 1
        s_tp = isf(entry_s) and low[i] < entry_s * (1.0 - sl_pct * 3.0) and prev_pos == -1
        if l_sl or s_sl or l_tp or s_tp:
            pos = 0
    return l_out, s_out


def _calc_smart_money(high: list[float], low: list[float]) -> tuple[list[bool], list[bool]]:
    n = len(high)
    isf = math.isfinite
    ph = _calc_pivot_high(high, 20, 20)
    pl = _calc_pivot_low(low, 20, 20)
    l_out = [False] * n
    s_out = [False] * n
    upd_h = upd_l = NAN
    ph_act = pl_act = False
    for i in range(n):
        if isf(ph[i]):
            upd_h = ph[i]
            ph_act = True
        if isf(pl[i]):
            upd_l = pl[i]
            pl_act = True
        if ph_act and high[i] > upd_h:
            l_out[i] = True
            ph_act = False
        if pl_act and low[i] < upd_l:
            s_out[i] = True
            pl_act = False
    return l_out, s_out


def _calc_xo(close: list[float]) -> tuple[list[bool], list[bool]]:
    n = len(close)
    f = _calc_ema(close, 12)
    s = _calc_ema(close, 25)
    l_out = [False] * n
    s_out = [False] * n
    cnt_b = cnt_s = 0
    prev_b = prev_s = False
    for i in range(n):
        buy = f[i] > s[i]
        sell = f[i] < s[i]
        if buy:
            cnt_b += 1
            cnt_s = 0
        elif sell:
            cnt_s += 1
            cnt_b = 0
        l_out[i] = cnt_b == 1 and cnt_s == 0 and buy and (not prev_b)
        s_out[i] = cnt_s == 1 and cnt_b == 0 and sell and (not prev_s)
        prev_b, prev_s = buy, sell
    return l_out, s_out


def _calc_three_period_rsi(close: list[float]) -> tuple[list[bool], list[bool]]:
    rsi14 = _calc_sma(_calc_rsi(close, 14), 2)
    sma14 = _calc_sma(rsi14, 14)
    rsi21 = _calc_sma(_calc_rsi(close, 21), 2)
    sma55 = _calc_sma(rsi21, 55)
    l1 = _calc_crossover(rsi14, sma14)
    s1 = _calc_crossunder(rsi14, sma14)
    l2 = _calc_crossover(rsi21, sma55)
    s2 = _calc_crossunder(rsi21, sma55)
    return [a or b for a, b in zip(l1, l2)], [a or b for a, b in zip(s1, s2)]


# ---------------------------------------------------------------------------
# Steven PA, DT + Real Dan Ta, and 18-Line VWAP Aggregated Labels
# ---------------------------------------------------------------------------

def _calc_steven_pa(
    open_: list[float], high: list[float], low: list[float], close: list[float],
    macd_global: list[float], spa_htf_ema: list[float],
) -> tuple[list[bool], list[bool]]:
    n = len(close)
    isf = math.isfinite
    di_p, di_m, adx = _calc_dmi(high, low, close, 14, 14)
    tr = _calc_tr(high, low, close)
    sum_tr14 = _calc_rolling_sum(tr, 14)
    hh14 = _calc_highest(high, 14)
    ll14 = _calc_lowest(low, 14)
    log14 = math.log10(14.0)
    ma20 = _calc_sma(close, 20)
    sw_hi = _calc_pivot_high(high, 5, 3)
    sw_lo = _calc_pivot_low(low, 5, 3)

    perfect_l = [False] * n
    perfect_s = [False] * n
    sh1 = sh2 = sl1 = sl2 = NAN
    bull_push_top = bull_pb_low = NAN
    bull_pb_bars = 0
    in_bull_pb = False
    bear_push_bot = bear_pb_high = NAN
    bear_pb_bars = 0
    in_bear_pb = False
    bull_push_cnt = bear_push_cnt = 0
    bull_3_warn = bear_3_warn = 0
    last_price_hi = last_macd_hi = last_price_lo = last_macd_lo = NAN

    def body_pct(idx: int) -> float:
        r = high[idx] - low[idx]
        return (abs(close[idx] - open_[idx]) / r * 100.0) if r > 0 else 0.0

    def confirm_bull(idx: int, min_b: float) -> bool:
        return close[idx] > open_[idx] and body_pct(idx) >= min_b and (close[idx] - low[idx]) > (high[idx] - low[idx]) * 0.5

    def confirm_bear(idx: int, min_b: float) -> bool:
        return close[idx] < open_[idx] and body_pct(idx) >= min_b and (high[idx] - close[idx]) > (high[idx] - low[idx]) * 0.5

    for i in range(n):
        r14 = hh14[i] - ll14[i]
        chop = (math.log10(sum_tr14[i] / r14) / log14 * 100.0) if (isf(r14) and r14 > 0 and isf(sum_tr14[i]) and sum_tr14[i] > 0) else 100.0
        slope = ((ma20[i] - ma20[i - 5]) / ma20[i - 5] * 100.0) if (i >= 5 and isf(ma20[i]) and isf(ma20[i - 5]) and ma20[i - 5] != 0) else 0.0
        is_chop = chop > 61.8 or not (isf(adx[i]) and adx[i] >= 20.0)
        is_bull = di_p[i] > di_m[i] and close[i] > ma20[i]
        is_bear = di_m[i] > di_p[i] and close[i] < ma20[i]
        is_chan = (not is_chop) and abs(slope) < 0.1
        mkt_state = 0 if is_chop else (2 if is_chan else (1 if is_bull else (-1 if is_bear else 0)))

        if isf(sw_hi[i]):
            sh2, sh1 = sh1, sw_hi[i]
            last_price_hi = sw_hi[i]
            last_macd_hi = macd_global[i - 3] if i >= 3 else NAN
        if isf(sw_lo[i]):
            sl2, sl1 = sl1, sw_lo[i]
            last_price_lo = sw_lo[i]
            last_macd_lo = macd_global[i - 3] if i >= 3 else NAN

        bull_struct = isf(sh1) and isf(sh2) and isf(sl1) and isf(sl2) and sh1 > sh2 and sl1 > sl2
        bear_struct = isf(sh1) and isf(sh2) and isf(sl1) and isf(sl2) and sh1 < sh2 and sl1 < sl2

        prev_in_bull = in_bull_pb
        prev_in_bear = in_bear_pb
        if i > 0:
            if mkt_state == 1 or bull_struct:
                if close[i] > ma20[i] and close[i] >= close[i - 1]:
                    if in_bull_pb:
                        in_bull_pb = False
                    bull_push_top = max(bull_push_top if isf(bull_push_top) else close[i], high[i])
                    bull_pb_bars = 0
                elif close[i] < close[i - 1] and isf(bull_push_top):
                    if not in_bull_pb:
                        in_bull_pb = True
                        bull_pb_low = low[i]
                    else:
                        bull_pb_low = min(bull_pb_low, low[i])
                    bull_pb_bars += 1
            if mkt_state == -1 or bear_struct:
                if close[i] < ma20[i] and close[i] <= close[i - 1]:
                    if in_bear_pb:
                        in_bear_pb = False
                    bear_push_bot = min(bear_push_bot if isf(bear_push_bot) else close[i], low[i])
                    bear_pb_bars = 0
                elif close[i] > close[i - 1] and isf(bear_push_bot):
                    if not in_bear_pb:
                        in_bear_pb = True
                        bear_pb_high = high[i]
                    else:
                        bear_pb_high = max(bear_pb_high, high[i])
                    bear_pb_bars += 1

        prev_b_cnt = bull_push_cnt
        prev_s_cnt = bear_push_cnt
        if not in_bull_pb:
            if prev_in_bull:
                bull_push_cnt = 0
            if confirm_bull(i, 40.0):
                bull_push_cnt += 1
        if not in_bear_pb:
            if prev_in_bear:
                bear_push_cnt = 0
            if confirm_bear(i, 40.0):
                bear_push_cnt += 1
        bull_3_warn = 5 if (bull_push_cnt >= 3 and prev_b_cnt < 3) else max(0, bull_3_warn - 1)
        bear_3_warn = 5 if (bear_push_cnt >= 3 and prev_s_cnt < 3) else max(0, bear_3_warn - 1)

        bear_div = isf(last_price_hi) and isf(last_macd_hi) and high[i] > last_price_hi and macd_global[i] < last_macd_hi
        bull_div = isf(last_price_lo) and isf(last_macd_lo) and low[i] < last_price_lo and macd_global[i] > last_macd_lo
        htf_bull = (not isf(spa_htf_ema[i])) or close[i] > spa_htf_ema[i]
        htf_bear = (not isf(spa_htf_ema[i])) or close[i] < spa_htf_ema[i]

        bull_retrace_ok = isf(bull_push_top) and isf(bull_pb_low) and isf(sl1) and ((bull_push_top - bull_pb_low) / max(bull_push_top - sl1, 0.0001) * 100.0 <= 40.0)
        bear_retrace_ok = isf(bear_push_bot) and isf(bear_pb_high) and isf(sh1) and ((bear_pb_high - bear_push_bot) / max(sh1 - bear_push_bot, 0.0001) * 100.0 <= 40.0)

        perfect_l[i] = (
            mkt_state == 1 and bull_struct and bull_3_warn == 0
            and prev_in_bull and (not in_bull_pb) and bull_pb_bars <= 4 and bull_retrace_ok
            and confirm_bull(i, 50.0) and macd_global[i] > 0 and htf_bull and (not bear_div)
        )
        perfect_s[i] = (
            mkt_state == -1 and bear_struct and bear_3_warn == 0
            and prev_in_bear and (not in_bear_pb) and bear_pb_bars <= 4 and bear_retrace_ok
            and confirm_bear(i, 50.0) and macd_global[i] < 0 and htf_bear and (not bull_div)
        )
    return perfect_l, perfect_s


def _calc_dt_system(
    open_: list[float], high: list[float], low: list[float], close: list[float],
    volume: list[float], times_sec: list[float],
    vwap_new: list[float], macd_global: list[float], signal_global: list[float],
    long_filter_signal: list[bool], short_filter_signal: list[bool],
    long_two_consec: list[bool], short_two_consec: list[bool],
    bars_30m: int,
) -> dict[str, list[bool]]:
    n = len(close)
    isf = math.isfinite
    ma_fast = _calc_ema(close, 20)
    ma_mid = _calc_ema(close, 60)
    ma_slow = _calc_ema(close, 120)
    vwap = _calc_sma(vwap_new, 3)
    rsi = _calc_rsi(close, 14)
    vol_ma = _calc_sma(volume, 20)

    hi_lag1 = [NAN] + high[:-1]
    lo_lag1 = [NAN] + low[:-1]
    macd_lag1 = [NAN] + macd_global[:-1]
    hh5 = _calc_highest(hi_lag1, 5)
    ll5 = _calc_lowest(lo_lag1, 5)
    macd_hh5 = _calc_highest(macd_lag1, 5)
    macd_ll5 = _calc_lowest(macd_lag1, 5)

    piv_hi = _calc_pivot_high(high, 5, 5)
    piv_lo = _calc_pivot_low(low, 5, 5)

    long_sig = [False] * n
    short_sig = [False] * n
    long_final = [False] * n
    short_final = [False] * n
    last_ph = prev_ph = last_pl = prev_pl = NAN
    long_last_bar = short_last_bar = 0

    for i in range(n):
        if isf(piv_hi[i]):
            prev_ph, last_ph = last_ph, piv_hi[i]
        if isf(piv_lo[i]):
            prev_pl, last_pl = last_pl, piv_lo[i]

        hh = isf(last_ph) and isf(prev_ph) and last_ph > prev_ph
        hl = isf(last_pl) and isf(prev_pl) and last_pl > prev_pl
        lh = isf(last_ph) and isf(prev_ph) and last_ph < prev_ph
        ll = isf(last_pl) and isf(prev_pl) and last_pl < prev_pl

        body = abs(close[i] - open_[i])
        full_rng = high[i] - low[i]
        up_sh = high[i] - max(close[i], open_[i])
        lo_sh = min(close[i], open_[i]) - low[i]
        is_bull = close[i] > open_[i]
        is_bear = close[i] < open_[i]
        doji = full_rng > 0 and (body / full_rng) < 0.1
        hammer = lo_sh >= body * 2.0 and up_sh < body * 0.3 and body > 0
        inv_hammer = up_sh >= body * 2.0 and lo_sh < body * 0.3 and body > 0
        bull_engulf = i > 0 and is_bull and close[i] > open_[i - 1] and open_[i] < close[i - 1] and (not doji)
        bear_engulf = i > 0 and is_bear and close[i] < open_[i - 1] and open_[i] > close[i - 1] and (not doji)
        piercing = i > 0 and is_bull and close[i - 1] < open_[i - 1] and open_[i] < close[i - 1] and close[i] > (open_[i - 1] + close[i - 1]) * 0.5 and close[i] < open_[i - 1]
        dark_cloud = i > 0 and is_bear and close[i - 1] > open_[i - 1] and open_[i] > high[i - 1] and close[i] < (open_[i - 1] + close[i - 1]) * 0.5 and close[i] > close[i - 1]

        bull_kline = (hammer and is_bull) or bull_engulf or piercing
        bear_kline = (inv_hammer and is_bear) or bear_engulf or dark_cloud

        bull_div = low[i] < ll5[i] and not (macd_global[i] < macd_ll5[i])
        bear_div = high[i] > hh5[i] and not (macd_global[i] > macd_hh5[i])

        is_high_vol = isf(vol_ma[i]) and volume[i] > vol_ma[i] * 1.5
        is_low_vol = isf(vol_ma[i]) and volume[i] < vol_ma[i] * 0.7
        vol_price_up = is_high_vol and is_bull
        vol_price_dn = is_high_vol and is_bear
        ma_mid_up = i > 0 and ma_mid[i] > ma_mid[i - 1]

        l_core = close[i] > vwap[i] and ma_fast[i] > ma_mid[i] and ma_mid[i] > ma_slow[i] and macd_global[i] > signal_global[i] and 50.0 < rsi[i] < 70.0
        s_core = close[i] < vwap[i] and ma_fast[i] < ma_mid[i] and ma_mid[i] < ma_slow[i] and macd_global[i] < signal_global[i] and 30.0 < rsi[i] < 50.0
        l_struct = (hh and hl) or (hh and ma_mid_up)
        s_struct = (lh and ll) or (ll and (not ma_mid_up))
        l_vol = vol_price_up or (is_low_vol and is_bull)
        s_vol = vol_price_dn or (is_low_vol and is_bear)

        l_raw = l_core and (bull_kline or bull_div) and l_struct and l_vol
        s_raw = s_core and (bear_kline or bear_div) and s_struct and s_vol
        l_perf = l_core and bull_kline and l_struct and vol_price_up and not (rsi[i] > 70.0)
        s_perf = s_core and bear_kline and s_struct and vol_price_dn and not (rsi[i] < 30.0)

        l_s = l_raw and (i - long_last_bar) >= 5
        s_s = s_raw and (i - short_last_bar) >= 5
        if l_s:
            long_last_bar = i
        if s_s:
            short_last_bar = i

        long_sig[i] = l_s
        short_sig[i] = s_s
        long_final[i] = (l_s and long_filter_signal[i]) or (l_perf and long_filter_signal[i])
        short_final[i] = (s_s and short_filter_signal[i]) or (s_perf and short_filter_signal[i])

    l_cnt30 = _calc_rolling_sum([1.0 if v else 0.0 for v in long_final], bars_30m)
    s_cnt30 = _calc_rolling_sum([1.0 if v else 0.0 for v in short_final], bars_30m)
    long_confirm = [long_final[i] and isf(l_cnt30[i]) and l_cnt30[i] >= 2.0 for i in range(n)]
    short_confirm = [short_final[i] and isf(s_cnt30[i]) and s_cnt30[i] >= 2.0 for i in range(n)]

    win_sec = 35.0 * 60.0
    rdt_l_price = rdt_l_time = NAN
    rdt_l_cnt = 0
    rdt_l_fired = False
    rdt_s_price = rdt_s_time = NAN
    rdt_s_cnt = 0
    rdt_s_fired = False
    real_long = [False] * n
    real_short = [False] * n

    for i in range(n):
        t = times_sec[i]
        if long_confirm[i]:
            rdt_l_price, rdt_l_time, rdt_l_cnt, rdt_l_fired = close[i], t, 0, False
        if short_confirm[i]:
            rdt_s_price, rdt_s_time, rdt_s_cnt, rdt_s_fired = close[i], t, 0, False

        l_in = isf(rdt_l_time) and (t - rdt_l_time) <= win_sec
        s_in = isf(rdt_s_time) and (t - rdt_s_time) <= win_sec
        if l_in and long_two_consec[i]:
            rdt_l_cnt += 1
        if s_in and short_two_consec[i]:
            rdt_s_cnt += 1
        if (not l_in) and isf(rdt_l_time):
            rdt_l_time = rdt_l_price = NAN
            rdt_l_cnt = 0
            rdt_l_fired = False
        if (not s_in) and isf(rdt_s_time):
            rdt_s_time = rdt_s_price = NAN
            rdt_s_cnt = 0
            rdt_s_fired = False

        l_ok = isf(rdt_l_price) and close[i] <= rdt_l_price * 1.02
        s_ok = isf(rdt_s_price) and close[i] >= rdt_s_price * 0.98
        r_l = l_in and rdt_l_cnt >= 5 and l_ok and (not rdt_l_fired)
        r_s = s_in and rdt_s_cnt >= 5 and s_ok and (not rdt_s_fired)
        if r_l:
            rdt_l_fired = True
        if r_s:
            rdt_s_fired = True
        real_long[i] = r_l
        real_short[i] = r_s

    return {
        "long_signal": long_sig,
        "short_signal": short_sig,
        "long_final": long_final,
        "short_final": short_final,
        "long_confirm": long_confirm,
        "short_confirm": short_confirm,
        "real_long": real_long,
        "real_short": real_short,
    }


def _calc_agg_vwap_events(
    high: list[float], low: list[float], close: list[float], hl2: list[float],
    volume: list[float], times_sec: list[float],
    long_signal_filter: list[bool], short_signal_filter: list[bool],
    no_short_24h_5m: list[bool], no_long_24h_5m: list[bool],
    bars_10min: int, vwap_mult: float,
) -> list[dict[str, Any]]:
    n = len(close)
    isf = math.isfinite

    def period_band(keys: list[int]):
        vah = [NAN] * n
        poc = [NAN] * n
        val = [NAN] * n
        pvah = [NAN] * n
        ppoc = [NAN] * n
        pval = [NAN] * n
        s_pv = s_v = s_pv2 = 0.0
        last_key = -10**9
        cur_pvah = cur_ppoc = cur_pval = NAN
        for i in range(n):
            k = keys[i]
            if i > 0 and k != last_key:
                cur_pvah, cur_ppoc, cur_pval = vah[i - 1], poc[i - 1], val[i - 1]
                s_pv = hl2[i] * volume[i]
                s_v = volume[i]
                s_pv2 = hl2[i] * hl2[i] * volume[i]
            else:
                s_pv += hl2[i] * volume[i]
                s_v += volume[i]
                s_pv2 += hl2[i] * hl2[i] * volume[i]
            last_key = k
            if s_v > 0:
                v = s_pv / s_v
                sig = math.sqrt(max(s_pv2 / s_v - v * v, 0.0))
                vah[i] = v + vwap_mult * sig
                poc[i] = v
                val[i] = v - vwap_mult * sig
            pvah[i], ppoc[i], pval[i] = cur_pvah, cur_ppoc, cur_pval
        return vah, poc, val, pvah, ppoc, pval

    d_keys = [int(math.floor(t / 86400.0)) for t in times_sec]
    w_keys: list[int] = []
    m_keys: list[int] = []
    for t in times_sec:
        dt = datetime.fromtimestamp(t, tz=timezone.utc)
        iso = dt.isocalendar()
        w_keys.append(iso[0] * 100 + iso[1])
        m_keys.append(dt.year * 100 + dt.month)

    d_b = period_band(d_keys)
    w_b = period_band(w_keys)
    m_b = period_band(m_keys)

    agg_l_raw = [False] * n
    agg_s_raw = [False] * n
    for i in range(5, n):
        l5 = long_signal_filter[i] and long_signal_filter[i - 1] and long_signal_filter[i - 2] and long_signal_filter[i - 3] and long_signal_filter[i - 4]
        s5 = short_signal_filter[i] and short_signal_filter[i - 1] and short_signal_filter[i - 2] and short_signal_filter[i - 3] and short_signal_filter[i - 4]
        agg_l_raw[i] = l5 and (not long_signal_filter[i - 5]) and no_short_24h_5m[i]
        agg_s_raw[i] = s5 and (not short_signal_filter[i - 5]) and no_long_24h_5m[i]

    since_agg_l = _calc_bars_since(agg_l_raw)
    since_agg_s = _calc_bars_since(agg_s_raw)
    agg_l_fired = False
    agg_s_fired = False
    events: list[dict[str, Any]] = []

    for i in range(n):
        if agg_l_raw[i]:
            agg_l_fired = False
        if agg_s_raw[i]:
            agg_s_fired = False
        l_conf = long_signal_filter[i] and 1 <= since_agg_l[i] <= bars_10min and (not agg_l_fired)
        s_conf = short_signal_filter[i] and 1 <= since_agg_s[i] <= bars_10min and (not agg_s_fired)
        if l_conf:
            agg_l_fired = True
        if s_conf:
            agg_s_fired = True
        if not (l_conf or s_conf):
            continue

        all18 = (
            d_b[0][i], d_b[1][i], d_b[2][i], d_b[3][i], d_b[4][i], d_b[5][i],
            w_b[0][i], w_b[1][i], w_b[2][i], w_b[3][i], w_b[4][i], w_b[5][i],
            m_b[0][i], m_b[1][i], m_b[2][i], m_b[3][i], m_b[4][i], m_b[5][i],
        )
        if any(isf(v) and low[i] <= v <= high[i] for v in all18):
            continue

        r1 = NAN
        s1 = NAN
        for v in all18[3:]:
            if not isf(v):
                continue
            if v > close[i]:
                if (not isf(r1)) or v < r1:
                    r1 = v
            elif v < close[i]:
                if (not isf(s1)) or v > s1:
                    s1 = v
        r1_pct = ((r1 / close[i] - 1.0) * 100.0) if (isf(r1) and close[i] > 0) else NAN
        s1_pct = ((close[i] / s1 - 1.0) * 100.0) if (isf(s1) and s1 > 0) else NAN

        if l_conf:
            score = sum(1 for v in all18 if isf(v) and close[i] > v)
            rr = (r1_pct / s1_pct) if (isf(r1_pct) and isf(s1_pct) and s1_pct > 0) else NAN
            perf = isf(rr) and rr >= 3.0
            events.append({
                "bar_index": i,
                "time_ms": int(round(times_sec[i] * 1000.0)),
                "direction": "long",
                "signal_kind": "agg_perfect" if perf else "agg",
                "is_perfect_rr": perf,
                "score": score,
                "rr": round(rr, 2) if isf(rr) else None,
                "price": close[i],
                "title": f"🔥聚多 {score}/18 ⭐完美信号" if perf else f"🔥聚多 {score}/18",
            })
        if s_conf:
            score = sum(1 for v in all18 if isf(v) and close[i] < v)
            rr = (s1_pct / r1_pct) if (isf(s1_pct) and isf(r1_pct) and r1_pct > 0) else NAN
            perf = isf(rr) and rr >= 3.0
            events.append({
                "bar_index": i,
                "time_ms": int(round(times_sec[i] * 1000.0)),
                "direction": "short",
                "signal_kind": "agg_perfect" if perf else "agg",
                "is_perfect_rr": perf,
                "score": score,
                "rr": round(rr, 2) if isf(rr) else None,
                "price": close[i],
                "title": f"🔥聚空 {score}/18 ⭐完美信号" if perf else f"🔥聚空 {score}/18",
            })
    return events


# ---------------------------------------------------------------------------
# Public Compute Entry Point
# ---------------------------------------------------------------------------

def compute_order_signal_v3(
    symbol: str,
    candles: Sequence[Any],
    period: str,
    *,
    m5_candles: Optional[Sequence[Any]] = None,
    h1_candles: Optional[Sequence[Any]] = None,
    ultra_short_filter_hours: int = 24,
    vwap_mult: float = 1.28,
) -> dict[str, Any]:
    """Compute Order Signal V3.0 over ascending closed bars and return curated signal events."""
    bars = _normalize_bars(candles)
    n = len(bars)
    if n < 20 or period not in PERIOD_SECONDS:
        return {"agg": [], "spa": [], "real": [], "all": []}

    period_sec = PERIOD_SECONDS[period]
    is_minutes = period_sec < 86400.0
    tf_mult = max(1.0, period_sec / 60.0)
    is_not_five_min = (period != "5m")
    is_btc = _short_symbol(symbol).startswith("BTC")

    lookback_24h = max(1, _half_away_round((ultra_short_filter_hours * 60.0) / tf_mult)) if is_minutes else 4
    bars_24h = min(499, max(1, _half_away_round(1440.0 / tf_mult) if is_minutes else 1))
    bars_10min = max(1, _half_away_round(10.0 / tf_mult)) if is_minutes else 2
    bars_30m_dt = max(1, _half_away_round(30.0 / tf_mult))

    times_sec = [b[0] for b in bars]
    times_ms = [t * 1000.0 for t in times_sec]
    open_ = [b[1] for b in bars]
    high = [b[2] for b in bars]
    low = [b[3] for b in bars]
    close = [b[4] for b in bars]
    volume = [b[5] for b in bars]
    hl2 = [(high[i] + low[i]) * 0.5 for i in range(n)]
    hlc3 = [(high[i] + low[i] + close[i]) / 3.0 for i in range(n)]

    # 1. Multi-timeframe alignment (5m / 10m / 15m / 1H)
    m5_source = bars if period == "5m" else (_normalize_bars(m5_candles) if m5_candles else bars)
    m10_source = resample_candles(m5_source, 600.0)
    m15_source = bars if period == "15m" else resample_candles(m5_source, 900.0)
    h1_source = bars if period == "1H" else (_normalize_bars(h1_candles) if h1_candles else resample_candles(m5_source, 3600.0))

    m5_c = [b[4] for b in m5_source]
    m5_sar = _calc_sar([b[2] for b in m5_source], [b[3] for b in m5_source], 0.005, 0.001, 0.1)
    m5_e13 = _calc_ema(m5_c, 13)
    m5_e21 = _calc_ema(m5_c, 21)
    m5_e34 = _calc_ema(m5_c, 34)
    m5_e55 = _calc_ema(m5_c, 55)

    m10_c = [b[4] for b in m10_source]
    m10_sar = _calc_sar([b[2] for b in m10_source], [b[3] for b in m10_source], 0.005, 0.001, 0.1)
    m15_c = [b[4] for b in m15_source]
    m15_sar = _calc_sar([b[2] for b in m15_source], [b[3] for b in m15_source], 0.005, 0.001, 0.1)

    h1_c = [b[4] for b in h1_source]
    h1_e60 = _calc_ema(h1_c, 60)
    h1_e144 = _calc_ema(h1_c, 144)

    m5_t = [b[0] for b in m5_source]
    m10_t = [b[0] for b in m10_source]
    m15_t = [b[0] for b in m15_source]
    h1_t = [b[0] for b in h1_source]

    r5_c = _align_series(times_sec, period_sec, m5_t, 300.0, m5_c)
    r5_sar = _align_series(times_sec, period_sec, m5_t, 300.0, m5_sar)
    r5_e13 = _align_series(times_sec, period_sec, m5_t, 300.0, m5_e13)
    r5_e21 = _align_series(times_sec, period_sec, m5_t, 300.0, m5_e21)
    r5_e34 = _align_series(times_sec, period_sec, m5_t, 300.0, m5_e34)
    r5_e55 = _align_series(times_sec, period_sec, m5_t, 300.0, m5_e55)
    r10_c = _align_series(times_sec, period_sec, m10_t, 600.0, m10_c)
    r10_sar = _align_series(times_sec, period_sec, m10_t, 600.0, m10_sar)
    r15_c = _align_series(times_sec, period_sec, m15_t, 900.0, m15_c)
    r15_sar = _align_series(times_sec, period_sec, m15_t, 900.0, m15_sar)
    r60_c = _align_series(times_sec, period_sec, h1_t, 3600.0, h1_c)
    r60_e60 = _align_series(times_sec, period_sec, h1_t, 3600.0, h1_e60)
    spa_htf_ema = _align_series(times_sec, period_sec, h1_t, 3600.0, h1_e144)

    isf = math.isfinite
    c5_arr = [NAN] * n
    s5_arr = [NAN] * n
    e13_arr = [NAN] * n
    e21_arr = [NAN] * n
    e34_arr = [NAN] * n
    e55_arr = [NAN] * n
    c10_arr = [NAN] * n
    s10_arr = [NAN] * n
    c15_arr = [NAN] * n
    s15_arr = [NAN] * n
    e60_arr = [NAN] * n

    last5 = last10 = last15 = last60 = 0.0
    c5 = s5 = e13 = e21 = e34 = e55 = c10 = s10 = c15 = s15 = c60 = e60 = NAN
    for i in range(n):
        t = times_ms[i]
        first = i == 0
        if (t - last5) >= 300_000.0 or first or not isf(c5):
            c5, s5, e13, e21, e34, e55, last5 = r5_c[i], r5_sar[i], r5_e13[i], r5_e21[i], r5_e34[i], r5_e55[i], t
        if (t - last10) >= 600_000.0 or first or not isf(c10):
            c10, s10, last10 = r10_c[i], r10_sar[i], t
        if (t - last15) >= 900_000.0 or first or not isf(c15):
            c15, s15, last15 = r15_c[i], r15_sar[i], t
        if (t - last60) >= 3_600_000.0 or first or not isf(c60):
            c60, e60, last60 = r60_c[i], r60_e60[i], t
        c5_arr[i], s5_arr[i] = c5, s5
        e13_arr[i], e21_arr[i], e34_arr[i], e55_arr[i] = e13, e21, e34, e55
        c10_arr[i], s10_arr[i] = c10, s10
        c15_arr[i], s15_arr[i] = c15, s15
        e60_arr[i] = e60

    cx13 = _calc_cross(c5_arr, e13_arr)
    cx21 = _calc_cross(c5_arr, e21_arr)
    cx34 = _calc_cross(c5_arr, e34_arr)
    cx55 = _calc_cross(c5_arr, e55_arr)

    l_common = [False] * n
    s_common = [False] * n
    for i in range(n):
        no_5m_cx = not (cx13[i] or cx21[i] or cx34[i] or cx55[i])
        bull_align5 = e13_arr[i] > e21_arr[i] > e34_arr[i] > e55_arr[i] and no_5m_cx
        bear_align5 = e13_arr[i] < e21_arr[i] < e34_arr[i] < e55_arr[i] and no_5m_cx
        if is_not_five_min:
            if is_btc:
                l_common[i] = (c10_arr[i] > s10_arr[i] and c5_arr[i] > s5_arr[i]) and bull_align5
                s_common[i] = (c10_arr[i] < s10_arr[i] and c5_arr[i] < s5_arr[i]) and bear_align5
            else:
                l_common[i] = (c10_arr[i] > s10_arr[i] and c5_arr[i] > s5_arr[i] and c15_arr[i] > s15_arr[i]) and bull_align5
                s_common[i] = (c10_arr[i] < s10_arr[i] and c5_arr[i] < s5_arr[i] and c15_arr[i] < s15_arr[i]) and bear_align5
        else:
            l_common[i] = (c10_arr[i] > s10_arr[i] or c5_arr[i] > s5_arr[i]) and bull_align5
            s_common[i] = (c10_arr[i] < s10_arr[i] or c5_arr[i] < s5_arr[i]) and bear_align5

    # 2. Global Core Series
    parabolic_sar = _calc_sar(high, low, 0.005, 0.001, 0.1)
    vwap_new = _calc_daily_vwap(hlc3, volume, times_sec)
    smooth_vwap = _calc_sma(vwap_new, 5)
    ma13 = _calc_ema(close, 13)
    ma21 = _calc_ema(close, 21)
    ma34 = _calc_ema(close, 34)
    ma55 = _calc_ema(close, 55)
    bull_filter = [ma13[i] > ma21[i] > ma34[i] > ma55[i] for i in range(n)]
    bear_filter = [ma13[i] < ma21[i] < ma34[i] < ma55[i] for i in range(n)]

    co_13_55 = _calc_crossover(ma13, ma55)
    cu_13_55 = _calc_crossunder(ma13, ma55)
    big_bull = [False] * n
    big_bear = [False] * n
    b_a = s_a = False
    for i in range(n):
        if co_13_55[i]:
            b_a = True
        if bear_filter[i] or cu_13_55[i]:
            b_a = False
        if cu_13_55[i]:
            s_a = True
        if bull_filter[i] or co_13_55[i]:
            s_a = False
        big_bull[i], big_bear[i] = b_a, s_a

    di_p_m, di_m_m, adx_m = _calc_adx_masanakamura(high, low, close, 14)
    macd_g, sig_g, _ = _calc_macd(close, 12, 26, 9)
    rsi_g = _calc_rsi(close, 14)
    filt_l, filt_s = _calc_stc_filter(close, 80, 27, 50)

    # 3. Box-v6 Core
    _, _, adx_box = _calc_dmi(high, low, close, 14, 14)
    ssl_box = _calc_ssl(high, low, close, 55)
    box_ma = _calc_covwma(hlc3, 24)
    box_sd = [v * 3.0 for v in _calc_stdev(hlc3, 24)]
    box_bu = [box_ma[i] + box_sd[i] for i in range(n)]
    box_bd = [box_ma[i] - box_sd[i] for i in range(n)]
    box_bw = [box_bu[i] - box_bd[i] for i in range(n)]
    box_buh = _calc_highest(box_bu, 24)
    box_bdl = _calc_lowest(box_bd, 24)
    box_hh = _calc_highest(hlc3, 24)
    box_ll = _calc_lowest(hlc3, 24)
    box_sqz = [False] * n
    box_boxh = [NAN] * n
    box_boxl = [NAN] * n
    for i in range(n):
        rng = box_buh[i] - box_bdl[i]
        sqp = (100.0 * box_bw[i] / rng) if (isf(rng) and rng != 0) else NAN
        sq = isf(sqp) and sqp < 50.0
        box_sqz[i] = sq
        box_boxh[i] = box_hh[i] if sq else hlc3[i]
        box_boxl[i] = box_ll[i] if sq else hlc3[i]
    box_bh = _calc_value_when(box_sqz, box_boxh, 1)
    box_bl = _calc_value_when(box_sqz, box_boxl, 1)

    qqe_up, qqe_dn = _calc_qqe(high, low, 14, 5, 8, 4.3)
    qqe_rsi = _calc_rsi(close, 5)
    bs_qu = _calc_bars_since(qqe_up)
    bs_qd = _calc_bars_since(qqe_dn)
    bs_ru = _calc_bars_since([isf(v) and v > 75.0 for v in qqe_rsi])
    bs_rd = _calc_bars_since([isf(v) and v < 22.0 for v in qqe_rsi])
    qqe_f_up = [False] * n
    qqe_f_dn = [False] * n
    for i in range(1, n):
        qqe_f_up[i] = qqe_dn[i] and bs_qu[i - 1] >= 0 and bs_ru[i - 1] >= 0 and bs_qu[i - 1] >= bs_ru[i - 1]
        qqe_f_dn[i] = qqe_up[i] and bs_qd[i - 1] >= 0 and bs_rd[i - 1] >= 0 and bs_qd[i - 1] >= bs_rd[i - 1]
    cu_bl = _calc_crossover(close, box_bl)
    cd_bh = _calc_crossunder(close, box_bh)
    dow = [_pine_day_of_week(t) for t in times_sec]

    # 4. 13 Sub-Signals
    s1 = _calc_quatro_sma(close, volume)
    s2 = _calc_wizard(open_, high, low, close, volume, hlc3, times_ms)
    s3 = _calc_pyramid(close, volume, di_p_m, di_m_m, adx_m)
    s4 = _calc_range_filter_signal(close, 100, 3.0)
    s5 = _calc_monster(close, rsi_g)
    s6 = _calc_ut_bot(high, low, close, volume, rsi_g, e60_arr)
    s7 = _calc_gua_shu(close, ssl_box, qqe_up, qqe_dn, qqe_f_up, qqe_f_dn, adx_box, dow, cu_bl, cd_bh)
    s8 = _calc_crude(open_, high, low, close)
    s9 = _calc_eth_modify(high, low, close, volume, hlc3, hl2)
    s10 = _calc_u_algo(high, low, close, hl2)
    s11 = _calc_smart_money(high, low)
    s12 = _calc_xo(close)
    s13 = _calc_three_period_rsi(close)

    # 5. Grouping, Total Filter & KAMA Consolidation Filter
    all_sigs = (s1, s2, s3, s4, s5, s6, s7, s8, s9, s10, s11, s12, s13)
    combined_l = [False] * n
    combined_s = [False] * n
    l_two_consec = [False] * n
    s_two_consec = [False] * n
    l_filter_sig = [False] * n
    s_filter_sig = [False] * n
    prev_l = prev_s = False

    for i in range(n):
        l_cnt = sum(1 for sig in all_sigs if sig[0][i])
        s_cnt = sum(1 for sig in all_sigs if sig[1][i])
        l_acc = (1 if s3[0][i] else 0) + (1 if s7[0][i] else 0) + (1 if s9[0][i] else 0)
        s_acc = (1 if s3[1][i] else 0) + (1 if s7[1][i] else 0) + (1 if s9[1][i] else 0)
        c_l = l_cnt > 0
        c_s = s_cnt > 0
        combined_l[i] = c_l
        combined_s[i] = c_s

        lo_k = max(0, i - 4)
        l_hist = sum(1 for k in range(lo_k, i + 1) if combined_l[k])
        s_hist = sum(1 for k in range(lo_k, i + 1) if combined_s[k])
        new_lh = (c_l and l_hist >= 2) or l_acc > 1
        new_sh = (c_s and s_hist >= 2) or s_acc > 1
        two_l = c_l and prev_l
        two_s = c_s and prev_s
        prev_l, prev_s = c_l, c_s

        prev_two_bear = i >= 2 and close[i - 1] < open_[i - 1] and close[i - 2] < open_[i - 2]
        prev_two_bull = i >= 2 and close[i - 1] > open_[i - 1] and close[i - 2] > open_[i - 2]
        sar_above = (isf(smooth_vwap[i]) and close[i] > smooth_vwap[i]) or (isf(parabolic_sar[i]) and close[i] > parabolic_sar[i])
        sar_below = (isf(smooth_vwap[i]) and close[i] < smooth_vwap[i]) or (isf(parabolic_sar[i]) and close[i] < parabolic_sar[i])

        lf = (s_hist == 0) and filt_l[i] and big_bull[i] and sar_above and (s_cnt < 1) and l_common[i] and (not prev_two_bear)
        sf = (l_hist == 0) and filt_s[i] and big_bear[i] and sar_below and (l_cnt < 1) and s_common[i] and (not prev_two_bull)
        l_filter_sig[i] = lf
        s_filter_sig[i] = sf
        l_two_consec[i] = lf and (two_l or new_lh)
        s_two_consec[i] = sf and (two_s or new_sh)

    kama5m = _calc_self_powered_kama(close, 20)
    l_sig_filter = [False] * n
    s_sig_filter = [False] * n
    for i in range(n):
        flat = False
        if i > 0 and isf(kama5m[i]) and isf(kama5m[i - 1]) and kama5m[i - 1] != 0:
            ratio = kama5m[i] / kama5m[i - 1]
            flat = 0.9995 < ratio < 1.0005
        l_sig_filter[i] = l_two_consec[i] and (not flat)
        s_sig_filter[i] = s_two_consec[i] and (not flat)

    # 6. Steven PA (SPA)
    spa_pl, spa_ps = _calc_steven_pa(open_, high, low, close, macd_g, spa_htf_ema)
    spa_pro_l = [False] * n
    spa_pro_s = [False] * n
    for i in range(n):
        c24 = close[i - bars_24h] if i >= bars_24h else close[i]
        chg24 = (abs(close[i] - c24) / c24 * 100.0) if c24 > 0 else 0.0
        vol_ok = chg24 <= 15.0
        spa_pro_l[i] = l_two_consec[i] and spa_pl[i] and vol_ok
        spa_pro_s[i] = s_two_consec[i] and spa_ps[i] and vol_ok

    # 7. DT System + Real Dan Ta
    dt = _calc_dt_system(
        open_, high, low, close, volume, times_sec,
        vwap_new, macd_g, sig_g,
        l_filter_sig, s_filter_sig, l_two_consec, s_two_consec,
        bars_30m_dt,
    )

    # 8. 24h Opposite-Side Cooldown Lock
    bs_s5 = _calc_bars_since(s_sig_filter)
    bs_l5 = _calc_bars_since(l_sig_filter)
    bs_sd = _calc_bars_since(dt["short_signal"])
    bs_ld = _calc_bars_since(dt["long_signal"])
    bs_sn = _calc_bars_since(s_two_consec)
    bs_ln = _calc_bars_since(l_two_consec)

    no_s24_5m = [bs_s5[i] < 0 or bs_s5[i] > lookback_24h for i in range(n)]
    no_l24_5m = [bs_l5[i] < 0 or bs_l5[i] > lookback_24h for i in range(n)]
    no_s24 = [no_s24_5m[i] and (bs_sd[i] < 0 or bs_sd[i] > lookback_24h) and (bs_sn[i] < 0 or bs_sn[i] > lookback_24h) for i in range(n)]
    no_l24 = [no_l24_5m[i] and (bs_ld[i] < 0 or bs_ld[i] > lookback_24h) and (bs_ln[i] < 0 or bs_ln[i] > lookback_24h) for i in range(n)]

    # 9. Assemble Curated Signal Lists
    agg_events = _calc_agg_vwap_events(
        high, low, close, hl2, volume, times_sec,
        l_sig_filter, s_sig_filter, no_s24_5m, no_l24_5m,
        bars_10min, vwap_mult,
    )

    spa_events: list[dict[str, Any]] = []
    real_events: list[dict[str, Any]] = []
    for i in range(n):
        t_ms = int(round(times_sec[i] * 1000.0))
        if spa_pro_l[i] and no_s24[i]:
            spa_events.append({
                "bar_index": i, "time_ms": t_ms, "direction": "long",
                "signal_kind": "spa", "price": close[i], "title": "完美做多【SPA过滤】",
            })
        if spa_pro_s[i] and no_l24[i]:
            spa_events.append({
                "bar_index": i, "time_ms": t_ms, "direction": "short",
                "signal_kind": "spa", "price": close[i], "title": "完美做空【SPA过滤】",
            })
        if dt["real_long"][i] and no_s24[i]:
            real_events.append({
                "bar_index": i, "time_ms": t_ms, "direction": "long",
                "signal_kind": "real", "price": close[i], "title": "Real多",
            })
        if dt["real_short"][i] and no_l24[i]:
            real_events.append({
                "bar_index": i, "time_ms": t_ms, "direction": "short",
                "signal_kind": "real", "price": close[i], "title": "Real空",
            })

    return {
        "bar_count": n,
        "last_bar_index": n - 1,
        "last_time_ms": int(round(times_sec[-1] * 1000.0)),
        "agg": agg_events,
        "spa": spa_events,
        "real": real_events,
        "all": agg_events + spa_events + real_events,
    }


def evaluate_latest_closed_bar(
    symbol: str,
    candles: Sequence[Any],
    period: str,
    *,
    m5_candles: Optional[Sequence[Any]] = None,
    h1_candles: Optional[Sequence[Any]] = None,
) -> list[dict[str, Any]]:
    """Return all curated V3.0 signals (`agg_perfect` / `agg` / `spa` / `real`) firing on `candles[-1]`."""
    res = compute_order_signal_v3(symbol, candles, period, m5_candles=m5_candles, h1_candles=h1_candles)
    last_idx = res.get("last_bar_index", -1)
    if last_idx < 0:
        return []
    return [ev for ev in res["all"] if ev["bar_index"] == last_idx]
