"""Strictly causal BTC 4H & 1D regime classifier and zero-lookahead cross-sectional rank helpers.

All rolling indicators operate on exact uniform grids without bridging timestamp gaps,
and all cross-sectional selection signals strictly close at or before the decision bar
timestamp ``t`` (zero lookahead into ``(t, t+h]``).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

M5_MS = 5 * 60 * 1000
H1_MS = 60 * 60 * 1000
H4_MS = 4 * 60 * 60 * 1000
D1_MS = 24 * 60 * 60 * 1000


def build_causal_btc_regime_4h(
    btc_4h_npz: Path,
    *,
    shock_4h_ret_max: float = -0.03,
    shock_24h_ret_max: float = -0.06,
    shock_4h_vol_mult_min: float = 1.5,
    low_vol_window: int = 1080,
    low_vol_q: float = 0.25,
    low_vol_ema_spread_max: float = 0.012,
    shock_cooldown_bars: int = 6,
) -> pd.DataFrame:
    """Build strictly causal 4-state BTC 4H regime table on an exact uniform 4H grid.

    States (mutually exclusive, ordered by priority):
      1. ``shock_dump``: (ret_4h <= -3% or ret_24h <= -6%) and vol_ratio_4h >= 1.5
      2. ``low_vol_range``: non-shock, vol_7d <= causal rolling 180d 25th pct & |ema20/ema50 - 1| < 1.2%
      3. ``green_bull``: non-shock, non-low-vol, ema20 > ema50
      4. ``red_bear``: non-shock, non-low-vol, ema20 <= ema50
    """
    z = np.load(btc_4h_npz)
    ts4 = z["ts"].astype(np.int64)
    c4 = z["close"].astype(np.float64)
    v4 = z["volume"].astype(np.float64)
    cm4 = ts4 + H4_MS

    # Gap-safe segmented EMA20 & EMA50
    e20 = _segmented_ema(ts4, c4, H4_MS, 20)
    e50 = _segmented_ema(ts4, c4, H4_MS, 50)

    # Uniform 4H grid for gap-safe returns, volatility & volume ratios
    grid = np.arange(int(cm4[0]), int(cm4[-1]) + H4_MS, H4_MS, dtype=np.int64)
    c_s = pd.Series(c4, index=cm4).reindex(grid)
    v_s = pd.Series(v4, index=cm4).reindex(grid)

    ret_4h = (c_s / c_s.shift(1) - 1.0)
    ret_24h = (c_s / c_s.shift(6) - 1.0)
    ret_7d = (c_s / c_s.shift(42) - 1.0)
    ret_30d = (c_s / c_s.shift(180) - 1.0)
    vol_7d = ret_4h.rolling(42, min_periods=30).std()
    vol_7d_q25 = vol_7d.rolling(low_vol_window, min_periods=180).quantile(low_vol_q)
    # Volume ratio strictly against prior 42 bars (shifted by 1 so current bar does not dilute baseline)
    vol_base = v_s.shift(1).rolling(42, min_periods=24).mean()
    vol_ratio = v_s / vol_base.replace(0.0, np.nan)

    df = pd.DataFrame({
        "confirmed_ms": cm4,
        "btc_close": c4,
        "btc_volume": v4,
        "btc_ema20": e20,
        "btc_ema50": e50,
        "btc_ema_spread": (e20 - e50) / np.maximum(e50, 1e-12),
        "btc_4h_bull": e20 > e50,
        "btc_ret_4h": ret_4h.reindex(cm4).to_numpy(float),
        "btc_ret_24h": ret_24h.reindex(cm4).to_numpy(float),
        "btc_ret_7d": ret_7d.reindex(cm4).to_numpy(float),
        "btc_ret_30d": ret_30d.reindex(cm4).to_numpy(float),
        "btc_vol_7d": vol_7d.reindex(cm4).to_numpy(float),
        "btc_vol_7d_q25": vol_7d_q25.reindex(cm4).to_numpy(float),
        "btc_vol_ratio_4h": vol_ratio.reindex(cm4).to_numpy(float),
    })

    r4 = df["btc_ret_4h"].to_numpy(float)
    r24 = df["btc_ret_24h"].to_numpy(float)
    vr = df["btc_vol_ratio_4h"].to_numpy(float)
    v7 = df["btc_vol_7d"].to_numpy(float)
    vq = df["btc_vol_7d_q25"].to_numpy(float)
    esp = np.abs(df["btc_ema_spread"].to_numpy(float))
    bull = df["btc_4h_bull"].to_numpy(bool)

    is_shock = (
        (np.isfinite(r4) & (r4 <= shock_4h_ret_max) | (np.isfinite(r24) & (r24 <= shock_24h_ret_max)))
        & np.isfinite(vr)
        & (vr >= shock_4h_vol_mult_min)
    )
    is_low_vol = (
        (~is_shock)
        & np.isfinite(v7)
        & np.isfinite(vq)
        & (v7 <= vq)
        & np.isfinite(esp)
        & (esp < low_vol_ema_spread_max)
    )

    regime = np.where(
        is_shock,
        "shock_dump",
        np.where(is_low_vol, "low_vol_range", np.where(bull, "green_bull", "red_bear")),
    )
    df["btc_regime_4h"] = regime

    # Non-overlapping shock episodes (causal cooldown) for impulse-response diffusion study
    ep = np.zeros(len(df), dtype=bool)
    next_ok = 0
    for i in range(len(df)):
        if is_shock[i] and i >= next_ok:
            ep[i] = True
            next_ok = i + shock_cooldown_bars
    df["is_shock_episode"] = ep

    # Mirror positive shock-pump episodes for asymmetric comparison
    is_pump = (
        (np.isfinite(r4) & (r4 >= abs(shock_4h_ret_max)) | (np.isfinite(r24) & (r24 >= abs(shock_24h_ret_max))))
        & np.isfinite(vr)
        & (vr >= shock_4h_vol_mult_min)
    )
    ep_p = np.zeros(len(df), dtype=bool)
    next_p = 0
    for i in range(len(df)):
        if is_pump[i] and i >= next_p:
            ep_p[i] = True
            next_p = i + shock_cooldown_bars
    df["is_pump_episode"] = ep_p
    return df


def build_causal_btc_regime_1d(btc_1h_npz: Path) -> pd.DataFrame:
    """Strictly aggregate 1H BTC bars (24/24) to UTC daily bars and classify causal 4-state 1D regime."""
    z = np.load(btc_1h_npz)
    ts1 = z["ts"].astype(np.int64)
    c1 = z["close"].astype(np.float64)
    v1 = z["volume"].astype(np.float64)

    buckets = (ts1 // D1_MS) * D1_MS
    change = np.flatnonzero(np.diff(buckets) != 0) + 1
    starts = np.r_[0, change]
    ends = np.r_[change, len(ts1)]
    full = (ends - starts) == 24
    f_s = starts[full]
    f_e = ends[full]
    aligned = ts1[f_s] == buckets[f_s]
    f_s, f_e = f_s[aligned], f_e[aligned]

    ts_d = buckets[f_s]
    c_d = c1[f_e - 1]
    idx_mat = f_s[:, None] + np.arange(24, dtype=np.int64)[None, :]
    v_d = np.sum(v1[idx_mat], axis=1)
    cm_d = ts_d + D1_MS

    e20 = _segmented_ema(ts_d, c_d, D1_MS, 20)
    e50 = _segmented_ema(ts_d, c_d, D1_MS, 50)

    grid = np.arange(int(cm_d[0]), int(cm_d[-1]) + D1_MS, D1_MS, dtype=np.int64)
    cs = pd.Series(c_d, index=cm_d).reindex(grid)
    vs = pd.Series(v_d, index=cm_d).reindex(grid)
    r1d = cs / cs.shift(1) - 1.0
    vol30 = r1d.rolling(30, min_periods=20).std()
    vol30_q25 = vol30.rolling(180, min_periods=60).quantile(0.25)
    vratio = vs / vs.shift(1).rolling(14, min_periods=10).mean().replace(0.0, np.nan)

    df = pd.DataFrame({
        "confirmed_ms": cm_d,
        "btc_1d_close": c_d,
        "btc_1d_ema20": e20,
        "btc_1d_ema50": e50,
        "btc_1d_bull": e20 > e50,
        "btc_ret_1d": r1d.reindex(cm_d).to_numpy(float),
        "btc_vol_30d": vol30.reindex(cm_d).to_numpy(float),
        "btc_vol_30d_q25": vol30_q25.reindex(cm_d).to_numpy(float),
        "btc_vol_ratio_1d": vratio.reindex(cm_d).to_numpy(float),
    })
    r1 = df["btc_ret_1d"].to_numpy(float)
    vr = df["btc_vol_ratio_1d"].to_numpy(float)
    v30 = df["btc_vol_30d"].to_numpy(float)
    vq = df["btc_vol_30d_q25"].to_numpy(float)
    esp = np.abs((e20 - e50) / np.maximum(e50, 1e-12))

    is_shock = np.isfinite(r1) & (r1 <= -0.05) & np.isfinite(vr) & (vr >= 1.5)
    is_low = (~is_shock) & np.isfinite(v30) & np.isfinite(vq) & (v30 <= vq) & (esp < 0.02)
    df["btc_regime_1d"] = np.where(
        is_shock, "shock_dump", np.where(is_low, "low_vol_range", np.where(e20 > e50, "green_bull", "red_bear")),
    )
    return df


def _segmented_ema(ts: np.ndarray, close: np.ndarray, step_ms: int, span: int) -> np.ndarray:
    """Gap-safe EMA(span, adjust=False) resetting at every timestamp gap."""
    n = len(ts)
    out = np.full(n, np.nan, dtype=np.float64)
    if n == 0:
        return out
    alpha = 2.0 / (span + 1.0)
    one_m = 1.0 - alpha
    breaks = np.flatnonzero(np.diff(ts) != step_ms) + 1
    starts = np.r_[0, breaks]
    ends = np.r_[breaks, n]
    for s, e in zip(starts, ends):
        val = float(close[s])
        out[s] = val
        for i in range(int(s) + 1, int(e)):
            val = alpha * float(close[i]) + one_m * val
            out[i] = val
    return out


def select_causal_ranked_baskets(
    scores_at_t: np.ndarray,
    eligible_mask: np.ndarray,
    symbols: list[str],
    *,
    k: int,
    min_eligible: int | None = None,
) -> dict[str, Any]:
    """Select strictly causal Top-K (strongest) and Bottom-K (weakest) non-overlapping symbols at time t.

    Ties are broken deterministically by symbol alphabetical order (never random or future data).
    ``scores_at_t`` MUST be computed strictly from bars closed at or before ``t``.
    """
    req = max(2 * k, min_eligible or (2 * k))
    valid = eligible_mask & np.isfinite(scores_at_t)
    elig_idx = np.flatnonzero(valid)
    if len(elig_idx) < req:
        return {"ok": False, "n_eligible": len(elig_idx), "top_k": [], "bot_k": [], "eligible": []}

    # Sort ascending by (score, symbol) for deterministic Bottom-K and descending for Top-K
    items = sorted(((float(scores_at_t[i]), symbols[i], int(i)) for i in elig_idx), key=lambda x: (x[0], x[1]))
    bot_k = [sym for _, sym, _ in items[:k]]
    top_k = [sym for _, sym, _ in reversed(items[-k:])]
    return {
        "ok": True,
        "n_eligible": len(elig_idx),
        "top_k": top_k,
        "bot_k": bot_k,
        "eligible": [sym for _, sym, _ in items],
    }
