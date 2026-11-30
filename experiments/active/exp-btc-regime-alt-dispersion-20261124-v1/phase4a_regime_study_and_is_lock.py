"""Phase 4A: 6-Year BTC Causal Regime -> Altcoin Asymmetric Transmission & Dispersion Census
+ Strict IS-Only Rule Locking for Directions A, B, and C.

Covers:
  1. Strictly causal BTC 4H & 1D 4-state regimes (green_bull, red_bear, shock_dump, low_vol_range).
  2. Full-market 632-coin main pool + 680-coin complete survivor-bias-corrected pool (incl. 29 early
     delisted + 19 new 2026 coins) on uniform gap-safe 4H & 1H grids.
  3. Upside vs downside conditional Beta asymmetry across causal 30d turnover tiers, coin listing age
     tiers, and lagged 30d relative Beta terciles (with ISO-week clustered bootstrap 95% CIs).
  4. Impulse-response diffusion lag (+1H, +4H, +24H, +72H) following BTC volume-confirmed shock dumps
     (and mirror pumps) across liquidity, age, Beta tiers, and 632 vs 680 pools.
  5. Cross-sectional return dispersion (Std, IQR, P90-P10) across BTC regimes & IS/OOS splits.
  6. Strict IS-only (2020-03-01 .. 2025-06-30) minimal rule locking for:
       - Direction A: BTC bear-regime short Bottom-K weak alts (vs same-regime random-alt shorts)
       - Direction B: Market-neutral Long Top-K / Long BTC + Short Bottom-K weak alts
       - Direction C: Cross-Phase IS-locked portfolio ablations targeting the 35% MTM DD red line
     (Actual trade execution, stops, 4-leg OKX Lv1 fees, slippage, real/extreme funding, and hourly/5m
     MTM DD are computed exclusively once by NautilusTrader 1.231.0 in Phase 4B.)

Run with:
  /Users/zhangzc/.local/bin/nautilus-python experiments/active/exp-btc-regime-alt-dispersion-20261124-v1/phase4a_regime_study_and_is_lock.py
"""
from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SHARED = ROOT / "experiments/active/exp-trendline4h-fullmarket-20261124-shared"
for _p in (HERE, SHARED, ROOT):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import btc_regime_features as brf

CFG = json.loads((HERE / "config.json").read_text())
IS_START_MS = int(CFG["splits"]["is_start_ms"])
OOS_START_MS = int(CFG["splits"]["oos_start_ms"])
OOS_END_MS = int(CFG["splits"]["oos_end_ms"])
N_BOOT = int(CFG["bootstrap"]["n_boot"])
SEED = int(CFG["bootstrap"]["seed"])
REG_PARAMS = CFG["btc_regime_params"]


def week_cluster_beta_asymmetry(
    cm_ms: np.ndarray,
    r_btc: np.ndarray,
    r_alt: np.ndarray,
    *,
    n_boot: int = 2000,
    seed: int = SEED,
) -> dict[str, float | int]:
    """Estimate upside Beta (btc>0), downside Beta (btc<0), and Delta=Beta_dn - Beta_up with ISO-week bootstrap."""
    ok = np.isfinite(r_btc) & np.isfinite(r_alt)
    if np.sum(ok) < 20:
        return {
            "n_bars": int(np.sum(ok)), "n_up": 0, "n_dn": 0,
            "beta_up": float("nan"), "beta_dn": float("nan"), "delta_beta": float("nan"),
            "ratio_up": float("nan"), "ratio_dn": float("nan"),
            "delta_ci95_lo": float("nan"), "delta_ci95_hi": float("nan"), "delta_p_two": float("nan"),
            "n_weeks": 0,
        }
    t_ok = cm_ms[ok]
    xb = r_btc[ok]
    ya = r_alt[ok]
    up = xb > 0.0
    dn = xb < 0.0
    n_up, n_dn = int(np.sum(up)), int(np.sum(dn))
    if n_up < 8 or n_dn < 8:
        return {
            "n_bars": len(xb), "n_up": n_up, "n_dn": n_dn,
            "beta_up": float("nan"), "beta_dn": float("nan"), "delta_beta": float("nan"),
            "ratio_up": float("nan"), "ratio_dn": float("nan"),
            "delta_ci95_lo": float("nan"), "delta_ci95_hi": float("nan"), "delta_p_two": float("nan"),
            "n_weeks": 0,
        }

    def _beta_origin(x: np.ndarray, y: np.ndarray) -> float:
        # Through-origin conditional slope E[xy]/E[x^2] captures true directional leverage on up/down moves
        denom = float(np.dot(x, x))
        return float(np.dot(x, y) / denom) if denom > 1e-12 else float("nan")

    b_up = _beta_origin(xb[up], ya[up])
    b_dn = _beta_origin(xb[dn], ya[dn])
    ratio_up = float(np.mean(ya[up]) / np.mean(xb[up])) if abs(np.mean(xb[up])) > 1e-12 else float("nan")
    ratio_dn = float(np.mean(ya[dn]) / np.mean(xb[dn])) if abs(np.mean(xb[dn])) > 1e-12 else float("nan")

    # Group sufficient statistics by ISO week for fast exact week-clustered bootstrap
    dt = pd.to_datetime(t_ok, unit="ms", utc=True)
    iso = dt.isocalendar()
    wk_id = (iso["year"].astype(str) + "-W" + iso["week"].astype(str).str.zfill(2)).to_numpy(object)
    tmp = pd.DataFrame({
        "wk": wk_id,
        "xy_up": np.where(up, xb * ya, 0.0),
        "xx_up": np.where(up, xb * xb, 0.0),
        "xy_dn": np.where(dn, xb * ya, 0.0),
        "xx_dn": np.where(dn, xb * xb, 0.0),
    })
    g = tmp.groupby("wk").sum()
    nw = len(g)
    if nw < 4:
        return {
            "n_bars": len(xb), "n_up": n_up, "n_dn": n_dn,
            "beta_up": round(b_up, 4), "beta_dn": round(b_dn, 4), "delta_beta": round(b_dn - b_up, 4),
            "ratio_up": round(ratio_up, 4), "ratio_dn": round(ratio_dn, 4),
            "delta_ci95_lo": float("nan"), "delta_ci95_hi": float("nan"), "delta_p_two": float("nan"),
            "n_weeks": nw,
        }
    xy_u = g["xy_up"].to_numpy(float)
    xx_u = g["xx_up"].to_numpy(float)
    xy_d = g["xy_dn"].to_numpy(float)
    xx_d = g["xx_dn"].to_numpy(float)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, nw, size=(n_boot, nw))
    bu = xy_u[idx].sum(axis=1) / np.maximum(xx_u[idx].sum(axis=1), 1e-12)
    bd = xy_d[idx].sum(axis=1) / np.maximum(xx_d[idx].sum(axis=1), 1e-12)
    diff = bd - bu
    lo, hi = np.percentile(diff, [2.5, 97.5])
    p_two = min(1.0, 2.0 * min(float(np.mean(diff <= 0.0)), float(np.mean(diff >= 0.0))))
    return {
        "n_bars": len(xb),
        "n_up": n_up,
        "n_dn": n_dn,
        "beta_up": round(b_up, 4),
        "beta_dn": round(b_dn, 4),
        "delta_beta": round(b_dn - b_up, 4),
        "ratio_up": round(ratio_up, 4),
        "ratio_dn": round(ratio_dn, 4),
        "delta_ci95_lo": round(float(lo), 4),
        "delta_ci95_hi": round(float(hi), 4),
        "delta_p_two": round(p_two, 4),
        "n_weeks": nw,
    }


def event_bootstrap_mean(vals: np.ndarray, *, n_boot: int = 2000, seed: int = SEED) -> dict[str, float | int]:
    x = vals[np.isfinite(vals)]
    n = len(x)
    if n < 2:
        return {"n": n, "mean": float(np.mean(x)) if n == 1 else float("nan"), "ci95_lo": float("nan"), "ci95_hi": float("nan"), "p_two": float("nan")}
    rng = np.random.default_rng(seed)
    bm = x[rng.integers(0, n, size=(n_boot, n))].mean(axis=1)
    lo, hi = np.percentile(bm, [2.5, 97.5])
    p_two = min(1.0, 2.0 * min(float(np.mean(bm <= 0.0)), float(np.mean(bm >= 0.0))))
    return {
        "n": n,
        "mean": round(float(np.mean(x)), 3),
        "ci95_lo": round(float(lo), 3),
        "ci95_hi": round(float(hi), 3),
        "p_two": round(p_two, 4),
    }


def build_4h_panel_matrices(
    manifest_df: pd.DataFrame,
    btc4_df: pd.DataFrame,
) -> dict[str, Any]:
    """Build aligned uniform 4H matrices for all 680 symbols (zero lookahead)."""
    cm_grid = btc4_df["confirmed_ms"].to_numpy(np.int64)
    # Keep from 2020-01-01 through OOS_END_MS
    keep_t = cm_grid <= OOS_END_MS
    cm_grid = cm_grid[keep_t]
    btc4 = btc4_df[keep_t].reset_index(drop=True)
    n_t = len(cm_grid)
    t_to_i = {int(t): i for i, t in enumerate(cm_grid)}

    symbols = manifest_df["symbol"].tolist()
    pools = manifest_df["pool"].tolist()
    n_s = len(symbols)
    is_main632 = np.array([p == "main632" for p in pools], dtype=bool)
    is_btc = np.array([s == "BTCUSDT" for s in symbols], dtype=bool)

    listing_ms = np.empty(n_s, dtype=np.int64)
    delivery_ms = np.empty(n_s, dtype=np.int64)
    active_end_ms = np.empty(n_s, dtype=np.int64)
    for j, r in enumerate(manifest_df.itertuples(index=False)):
        ob = int(r.onboard_ms)
        ast = int(r.active_start_ms)
        listing_ms[j] = ob if ob > 0 else ast
        delivery_ms[j] = int(r.delivery_cutoff_ms)
        active_end_ms[j] = int(r.active_end_ms)

    close_mat = np.full((n_t, n_s), np.nan, dtype=np.float64)
    qvol_mat = np.full((n_t, n_s), np.nan, dtype=np.float64)

    for j, sym in enumerate(symbols):
        z = np.load(SHARED / "data_4h" / f"{sym}.npz")
        cm_s = z["ts"].astype(np.int64) + brf.H4_MS
        c_s = z["close"].astype(np.float64)
        v_s = z["volume"].astype(np.float64)
        # Map timestamps directly into cm_grid indices
        for k_i in range(len(cm_s)):
            ti = t_to_i.get(int(cm_s[k_i]))
            if ti is not None:
                close_mat[ti, j] = c_s[k_i]
                if math.isfinite(v_s[k_i]):
                    qvol_mat[ti, j] = c_s[k_i] * v_s[k_i]

    # Exact adjacent 4H return & 24H return (never bridges missing bars!)
    ret_4h = np.full((n_t, n_s), np.nan, dtype=np.float64)
    ret_4h[1:] = close_mat[1:] / close_mat[:-1] - 1.0
    ret_24h = np.full((n_t, n_s), np.nan, dtype=np.float64)
    ret_24h[6:] = close_mat[6:] / close_mat[:-6] - 1.0

    # Strictly closed multi-day trailing returns at bar t (for causal ranking at decision time t)
    ret_7d = np.full((n_t, n_s), np.nan, dtype=np.float64)
    ret_14d = np.full((n_t, n_s), np.nan, dtype=np.float64)
    ret_30d = np.full((n_t, n_s), np.nan, dtype=np.float64)
    ret_7d[42:] = close_mat[42:] / close_mat[:-42] - 1.0
    ret_14d[84:] = close_mat[84:] / close_mat[:-84] - 1.0
    ret_30d[180:] = close_mat[180:] / close_mat[:-180] - 1.0

    # Forward returns strictly in (t, t+h] for IS-only screening (never leaked into features!)
    fwd_72h = np.full((n_t, n_s), np.nan, dtype=np.float64)
    fwd_144h = np.full((n_t, n_s), np.nan, dtype=np.float64)
    fwd_168h = np.full((n_t, n_s), np.nan, dtype=np.float64)
    fwd_72h[:-18] = close_mat[18:] / close_mat[:-18] - 1.0
    fwd_144h[:-36] = close_mat[36:] / close_mat[:-36] - 1.0
    fwd_168h[:-42] = close_mat[42:] / close_mat[:-42] - 1.0

    # Strictly causal 14d & 30d rolling USD turnover (closed at t; shifted by 1 for bar-t census)
    qv_zero = np.where(np.isfinite(qvol_mat), qvol_mat, 0.0)
    qv_cnt = np.isfinite(qvol_mat).astype(np.int32)
    cs_qv = np.vstack([np.zeros((1, n_s), dtype=np.float64), np.cumsum(qv_zero, axis=0)])
    cs_cnt = np.vstack([np.zeros((1, n_s), dtype=np.int32), np.cumsum(qv_cnt, axis=0)])

    turn_14d = np.full((n_t, n_s), np.nan, dtype=np.float64)
    turn_30d = np.full((n_t, n_s), np.nan, dtype=np.float64)
    # Closed up to and including bar t: slice [t-w+1 .. t] -> cs[t+1] - cs[t+1-w]
    c14 = cs_cnt[84:] - cs_cnt[:-84]
    t14 = cs_qv[84:] - cs_qv[:-84]
    turn_14d[83:] = np.where((c14 >= 42) & (t14 > 0.0), t14, np.nan)
    c30 = cs_cnt[180:] - cs_cnt[:-180]
    t30 = cs_qv[180:] - cs_qv[:-180]
    turn_30d[179:] = np.where((c30 >= 90) & (t30 > 0.0), t30, np.nan)

    # Strictly causal 30d rolling Beta relative to BTC (180 4H bars, min 120 paired bars)
    # Closed at t; for analyzing bar-t contemporaneous returns we use lag_beta_30d = shift(1)!
    btc_idx = int(np.flatnonzero(is_btc)[0])
    r_btc = ret_4h[:, btc_idx: btc_idx + 1]  # shape (T, 1)
    pair_ok = np.isfinite(ret_4h) & np.isfinite(r_btc)
    x_p = np.where(pair_ok, r_btc, 0.0)
    y_p = np.where(pair_ok, ret_4h, 0.0)
    cs_n = np.vstack([np.zeros((1, n_s)), np.cumsum(pair_ok.astype(np.float64), axis=0)])
    cs_x = np.vstack([np.zeros((1, n_s)), np.cumsum(x_p, axis=0)])
    cs_y = np.vstack([np.zeros((1, n_s)), np.cumsum(y_p, axis=0)])
    cs_xx = np.vstack([np.zeros((1, n_s)), np.cumsum(x_p * x_p, axis=0)])
    cs_xy = np.vstack([np.zeros((1, n_s)), np.cumsum(x_p * y_p, axis=0)])

    w_b = 180
    bn = cs_n[w_b:] - cs_n[:-w_b]
    bx = cs_x[w_b:] - cs_x[:-w_b]
    by = cs_y[w_b:] - cs_y[:-w_b]
    bxx = cs_xx[w_b:] - cs_xx[:-w_b]
    bxy = cs_xy[w_b:] - cs_xy[:-w_b]
    var_x = bxx - (bx * bx) / np.maximum(bn, 1.0)
    cov_xy = bxy - (bx * by) / np.maximum(bn, 1.0)
    beta_30d = np.full((n_t, n_s), np.nan, dtype=np.float64)
    beta_30d[w_b - 1:] = np.where((bn >= 120.0) & (var_x > 1e-10), cov_xy / np.maximum(var_x, 1e-12), np.nan)
    # Clip extreme numerical outlier betas for clean cross-sectional ranking
    beta_30d = np.where(np.isfinite(beta_30d), np.clip(beta_30d, -5.0, 10.0), np.nan)

    # Strictly lagged (t-1 closed) matrices for contemporaneous bar-t census (zero endogeneity!)
    lag_turn_30d = np.vstack([np.full((1, n_s), np.nan), turn_30d[:-1]])
    lag_beta_30d = np.vstack([np.full((1, n_s), np.nan), beta_30d[:-1]])

    age_days = (cm_grid[:, None] - listing_ms[None, :]) / float(brf.D1_MS)

    return {
        "cm_grid": cm_grid,
        "btc4": btc4,
        "symbols": symbols,
        "pools": pools,
        "is_main632": is_main632,
        "is_btc": is_btc,
        "btc_idx": btc_idx,
        "listing_ms": listing_ms,
        "delivery_ms": delivery_ms,
        "active_end_ms": active_end_ms,
        "close_mat": close_mat,
        "ret_4h": ret_4h,
        "ret_24h": ret_24h,
        "ret_7d": ret_7d,
        "ret_14d": ret_14d,
        "ret_30d": ret_30d,
        "fwd_72h": fwd_72h,
        "fwd_144h": fwd_144h,
        "fwd_168h": fwd_168h,
        "turn_14d": turn_14d,
        "turn_30d": turn_30d,
        "beta_30d": beta_30d,
        "lag_turn_30d": lag_turn_30d,
        "lag_beta_30d": lag_beta_30d,
        "age_days": age_days,
    }


def compute_bucket_masks_at_bar(
    panel: dict[str, Any],
    pool_name: str,
) -> dict[str, np.ndarray]:
    """Build strictly lagged/causal boolean masks (T, N) for altcoin stratification buckets."""
    n_t, n_s = panel["ret_4h"].shape
    base_alt = (~panel["is_btc"]) & (panel["is_main632"] if pool_name == "main632" else np.ones(n_s, dtype=bool))
    base_2d = np.broadcast_to(base_alt[None, :], (n_t, n_s)) & np.isfinite(panel["ret_4h"])

    age = panel["age_days"]
    lag_t30 = panel["lag_turn_30d"]
    lag_b30 = panel["lag_beta_30d"]

    # Row-wise quantiles strictly across active alts in this pool at bar t-1
    q_t25 = np.full(n_t, np.nan)
    q_t75 = np.full(n_t, np.nan)
    q_b33 = np.full(n_t, np.nan)
    q_b67 = np.full(n_t, np.nan)
    for t in range(n_t):
        m_t = base_2d[t] & np.isfinite(lag_t30[t])
        if np.sum(m_t) >= 12:
            q_t25[t], q_t75[t] = np.percentile(lag_t30[t, m_t], [25.0, 75.0])
        m_b = base_2d[t] & np.isfinite(lag_b30[t])
        if np.sum(m_b) >= 12:
            q_b33[t], q_b67[t] = np.percentile(lag_b30[t, m_b], [33.33, 66.67])

    masks: dict[str, np.ndarray] = {
        "ALL_ALTS": base_2d,
        "AGE_NEW_<90d": base_2d & (age >= 0.0) & (age < 90.0),
        "AGE_MID_90_365d": base_2d & (age >= 90.0) & (age < 365.0),
        "AGE_OLD_>=365d": base_2d & (age >= 365.0),
        "BETA_LOW": base_2d & np.isfinite(lag_b30) & (lag_b30 <= q_b33[:, None]),
        "BETA_MID": base_2d & np.isfinite(lag_b30) & (lag_b30 > q_b33[:, None]) & (lag_b30 <= q_b67[:, None]),
        "BETA_HIGH": base_2d & np.isfinite(lag_b30) & (lag_b30 > q_b67[:, None]),
    }
    if pool_name == "main632":
        masks["LIQ_TOP25"] = base_2d & np.isfinite(lag_t30) & (lag_t30 >= q_t75[:, None])
        masks["LIQ_MID50"] = base_2d & np.isfinite(lag_t30) & (lag_t30 > q_t25[:, None]) & (lag_t30 < q_t75[:, None])
        masks["LIQ_BOT25"] = base_2d & np.isfinite(lag_t30) & (lag_t30 <= q_t25[:, None])
    return masks


def run_shock_diffusion_1h_census(
    panel: dict[str, Any],
    manifest_df: pd.DataFrame,
) -> pd.DataFrame:
    """Measure exact +1H/+4H/+24H/+72H diffusion lags after causal BTC shock_dump & pump episodes on 1H bars."""
    btc4 = panel["btc4"]
    cm_grid = panel["cm_grid"]
    in_study = (cm_grid >= IS_START_MS) & (cm_grid < OOS_END_MS)
    dump_idx = np.flatnonzero(in_study & btc4["is_shock_episode"].to_numpy(bool))
    pump_idx = np.flatnonzero(in_study & btc4["is_pump_episode"].to_numpy(bool))

    episodes: list[tuple[str, int, int, str]] = []
    for i in dump_idx:
        t_ms = int(cm_grid[i])
        episodes.append(("shock_dump", int(i), t_ms, "IS" if t_ms < OOS_START_MS else "OOS"))
    for i in pump_idx:
        t_ms = int(cm_grid[i])
        episodes.append(("shock_pump", int(i), t_ms, "IS" if t_ms < OOS_START_MS else "OOS"))

    if not episodes:
        return pd.DataFrame()

    n_ep = len(episodes)
    symbols = panel["symbols"]
    n_s = len(symbols)
    horizons = (1, 4, 24, 72)

    # Compute exact 1H forward return matrix (n_ep, len(horizons), n_s)
    fwd_mat = np.full((n_ep, len(horizons), n_s), np.nan, dtype=np.float64)
    ep_times = np.array([e[2] for e in episodes], dtype=np.int64)

    for j, sym in enumerate(symbols):
        z1 = np.load(SHARED / "data_1h" / f"{sym}.npz")
        cm1 = z1["ts"].astype(np.int64) + brf.H1_MS
        c1 = z1["close"].astype(np.float64)
        idx_map = {int(t): idx for idx, t in enumerate(cm1)}
        for ei, t_ms in enumerate(ep_times):
            i0 = idx_map.get(int(t_ms))
            if i0 is None or c1[i0] <= 0.0:
                continue
            p0 = float(c1[i0])
            for hi, h_step in enumerate(horizons):
                j_pos = i0 + h_step
                if j_pos < len(cm1) and int(cm1[j_pos]) == int(t_ms) + h_step * brf.H1_MS and int(cm1[j_pos]) <= OOS_END_MS:
                    fwd_mat[ei, hi, j] = (float(c1[j_pos]) / p0 - 1.0) * 100.0  # in %

    btc_j = panel["btc_idx"]
    is_main = panel["is_main632"]
    is_btc = panel["is_btc"]
    age_days = panel["age_days"]
    turn30 = panel["turn_30d"]
    beta30 = panel["beta_30d"]

    # Build episode-level cross-sectional means per group (strictly causal buckets closed at t0!)
    ep_rows: list[dict[str, Any]] = []
    for ei, (ekind, ti, t_ms, sp) in enumerate(episodes):
        btc_h = fwd_mat[ei, :, btc_j]
        valid_632 = is_main & (~is_btc) & np.isfinite(fwd_mat[ei, 0])
        valid_680 = (~is_btc) & np.isfinite(fwd_mat[ei, 0])

        t30_row = turn30[ti]
        b30_row = beta30[ti]
        age_row = age_days[ti]
        t_ok = valid_632 & np.isfinite(t30_row)
        b_ok = valid_632 & np.isfinite(b30_row)
        q_t25, q_t75 = np.percentile(t30_row[t_ok], [25.0, 75.0]) if np.sum(t_ok) >= 12 else (np.nan, np.nan)
        q_b33, q_b67 = np.percentile(b30_row[b_ok], [33.33, 66.67]) if np.sum(b_ok) >= 12 else (np.nan, np.nan)

        groups_mask: dict[str, np.ndarray] = {
            "BTCUSDT": is_btc,
            "ALL_ALTS_632": valid_632,
            "ALL_ALTS_680": valid_680,
            "LIQ_TOP25": t_ok & (t30_row >= q_t75),
            "LIQ_BOT25": t_ok & (t30_row <= q_t25),
            "AGE_NEW_<90d": valid_632 & (age_row >= 0.0) & (age_row < 90.0),
            "AGE_OLD_>=365d": valid_632 & (age_row >= 365.0),
            "BETA_HIGH": b_ok & (b30_row > q_b67),
            "BETA_LOW": b_ok & (b30_row <= q_b33),
        }
        for gname, gm in groups_mask.items():
            for hi, h_step in enumerate(horizons):
                vals = fwd_mat[ei, hi, gm]
                vals_ok = vals[np.isfinite(vals)]
                if len(vals_ok) == 0:
                    continue
                m_ret = float(np.mean(vals_ok))
                ex_btc = m_ret - float(btc_h[hi]) if math.isfinite(float(btc_h[hi])) else float("nan")
                ep_rows.append({
                    "episode_kind": ekind,
                    "split": sp,
                    "episode_ms": t_ms,
                    "group": gname,
                    "horizon_h": h_step,
                    "n_coins": len(vals_ok),
                    "mean_ret_pct": m_ret,
                    "excess_vs_btc_pct": ex_btc,
                })

    ep_df = pd.DataFrame(ep_rows)
    out_rows: list[dict[str, Any]] = []
    for ekind in ("shock_dump", "shock_pump"):
        for sp in ("FULL", "IS", "OOS"):
            sub = ep_df[ep_df["episode_kind"] == ekind]
            if sp != "FULL":
                sub = sub[sub["split"] == sp]
            for gname in sorted(sub["group"].unique()):
                for h_step in horizons:
                    g = sub[(sub["group"] == gname) & (sub["horizon_h"] == h_step)]
                    if g.empty:
                        continue
                    br = event_bootstrap_mean(g["mean_ret_pct"].to_numpy(float), n_boot=1500, seed=SEED)
                    bx = event_bootstrap_mean(g["excess_vs_btc_pct"].to_numpy(float), n_boot=1500, seed=SEED + 1)
                    out_rows.append({
                        "episode_kind": ekind,
                        "split": sp,
                        "group": gname,
                        "horizon_h": h_step,
                        "n_episodes": len(g),
                        "avg_coins": round(float(g["n_coins"].mean()), 1),
                        "mean_ret_pct": br["mean"],
                        "ret_ci95_lo": br["ci95_lo"],
                        "ret_ci95_hi": br["ci95_hi"],
                        "ret_p_two": br["p_two"],
                        "excess_vs_btc_pct": bx["mean"],
                        "excess_ci95_lo": bx["ci95_lo"],
                        "excess_ci95_hi": bx["ci95_hi"],
                        "excess_p_two": bx["p_two"],
                    })
    return pd.DataFrame(out_rows)


def screen_is_only_rules(panel: dict[str, Any]) -> dict[str, Any]:
    """Strictly IS-only (2020-03-01 .. 2025-06-30) minimal selection for Directions A, B, and C.

    Computes simple closed-bar cross-sectional basket diagnostics strictly inside IS to lock
    minimal lookback/holding periods without touching OOS. Full realistic execution (stops,
    OKX Lv1 fees, 4-leg slippage, real funding, hourly/5m MTM DD) is run ONCE in Phase 4B via
    NautilusTrader 1.231.0.
    """
    cm = panel["cm_grid"]
    btc4 = panel["btc4"]
    btc_idx = panel["btc_idx"]
    is_main = panel["is_main632"]
    is_btc = panel["is_btc"]
    symbols = panel["symbols"]
    age_days = panel["age_days"]
    turn14 = panel["turn_14d"]

    # Strictly IS indices (ensure forward horizon stays strictly within IS too -> zero leakage!)
    is_mask = (cm >= IS_START_MS) & (cm < OOS_START_MS - 7 * brf.D1_MS)
    reg4 = btc4["btc_regime_4h"].to_numpy(object)
    # Bear gate for Direction A: BTC 4H red_bear or shock_dump (i.e. EMA20 <= EMA50 or active dump)
    is_bear_gate = (reg4 == "red_bear") | (reg4 == "shock_dump")

    rel_maps = {
        7: panel["ret_7d"] - panel["ret_7d"][:, btc_idx: btc_idx + 1],
        14: panel["ret_14d"] - panel["ret_14d"][:, btc_idx: btc_idx + 1],
        30: panel["ret_30d"] - panel["ret_30d"][:, btc_idx: btc_idx + 1],
    }
    fwd_maps = {
        72: panel["fwd_72h"],
        144: panel["fwd_144h"],
        168: panel["fwd_168h"],
    }

    rng = np.random.default_rng(SEED)

    # --- Direction A IS-only scan: lookback in {7,14,30} x hold_h in {72,144} ---
    a_scan_rows: list[dict[str, Any]] = []
    for lb_d in (7, 14, 30):
        scores = rel_maps[lb_d]
        for hold_h in (72, 144):
            step_bars = hold_h // 4
            fwd = fwd_maps[hold_h]
            sig_rets: list[float] = []
            rand_rets: list[float] = []
            next_ok = 0
            for t in np.flatnonzero(is_mask):
                if t < next_ok or (not is_bear_gate[t]):
                    continue
                # Strictly causal liquidity eligibility: main632 alt, age>=30d, top 60% 14d turnover
                base = is_main & (~is_btc) & (age_days[t] >= 30.0) & np.isfinite(turn14[t]) & np.isfinite(scores[t])
                if np.sum(base) < 25:
                    continue
                q40 = float(np.percentile(turn14[t, base], 40.0))
                elig = base & (turn14[t] >= q40)
                sel = brf.select_causal_ranked_baskets(scores[t], elig, symbols, k=10, min_eligible=25)
                if not sel["ok"]:
                    continue
                sym_to_j = {s: j for j, s in enumerate(symbols)}
                bot_j = [sym_to_j[s] for s in sel["bot_k"]]
                elig_j = [sym_to_j[s] for s in sel["eligible"]]
                f_bot = fwd[t, bot_j]
                f_el = fwd[t, elig_j]
                if not np.any(np.isfinite(f_bot)) or not np.any(np.isfinite(f_el)):
                    continue
                # Short return (before stop & fees, purely for IS selection rank)
                sig_r = float(-np.nanmean(f_bot) * 100.0) - 0.10  # approx 10bp RT taker fee
                # 5 random alt baskets average
                r_list = []
                for _ in range(5):
                    pk = rng.choice(elig_j, size=10, replace=False)
                    fv = fwd[t, pk]
                    if np.any(np.isfinite(fv)):
                        r_list.append(float(-np.nanmean(fv) * 100.0) - 0.10)
                if not r_list:
                    continue
                sig_rets.append(sig_r)
                rand_rets.append(float(np.mean(r_list)))
                next_ok = t + step_bars

            sr = np.array(sig_rets, dtype=float)
            rr = np.array(rand_rets, dtype=float)
            ex = sr - rr
            sharpe_ex = float(np.mean(ex) / max(np.std(ex, ddof=1), 1e-6)) if len(ex) >= 5 else -99.0
            a_scan_rows.append({
                "direction": "A_btc_bear_short_weak",
                "lookback_d": lb_d,
                "hold_h": hold_h,
                "n_is_episodes": len(sr),
                "is_sig_mean_pct": round(float(np.mean(sr)), 3) if len(sr) else float("nan"),
                "is_rand_mean_pct": round(float(np.mean(rr)), 3) if len(rr) else float("nan"),
                "is_excess_pct": round(float(np.mean(ex)), 3) if len(ex) else float("nan"),
                "is_excess_sharpe": round(sharpe_ex, 3),
            })

    a_df = pd.DataFrame(a_scan_rows).sort_values("is_excess_sharpe", ascending=False).reset_index(drop=True)
    best_a = a_df.iloc[0]

    # --- Direction B IS-only scan: lookback in {7,14,30} x rebalance_h in {72,168} ---
    b_scan_rows: list[dict[str, Any]] = []
    for lb_d in (7, 14, 30):
        scores = rel_maps[lb_d]
        for reb_h in (72, 168):
            step_bars = reb_h // 4
            fwd = fwd_maps[reb_h]
            b1_rets: list[float] = []
            b2_rets: list[float] = []
            # Non-overlapping UTC 00:00-aligned schedule inside IS
            is_idx = np.flatnonzero(is_mask)
            if len(is_idx) == 0:
                continue
            for t in is_idx[::step_bars]:
                base = is_main & (~is_btc) & (age_days[t] >= 30.0) & np.isfinite(turn14[t]) & np.isfinite(scores[t])
                if np.sum(base) < 30:
                    continue
                q40 = float(np.percentile(turn14[t, base], 40.0))
                elig = base & (turn14[t] >= q40)
                sel = brf.select_causal_ranked_baskets(scores[t], elig, symbols, k=10, min_eligible=30)
                if not sel["ok"]:
                    continue
                sym_to_j = {s: j for j, s in enumerate(symbols)}
                top_j = [sym_to_j[s] for s in sel["top_k"]]
                bot_j = [sym_to_j[s] for s in sel["bot_k"]]
                f_top = fwd[t, top_j]
                f_bot = fwd[t, bot_j]
                f_btc = float(fwd[t, btc_idx])
                if not (np.any(np.isfinite(f_top)) and np.any(np.isfinite(f_bot)) and math.isfinite(f_btc)):
                    continue
                # Dollar-neutral 0.5 long + 0.5 short minus 4-leg OKX Lv1 taker fee (10bp on 1x gross = 0.10%)
                r_b1 = 0.5 * (float(np.nanmean(f_top)) - float(np.nanmean(f_bot))) * 100.0 - 0.10
                r_b2 = 0.5 * (f_btc - float(np.nanmean(f_bot))) * 100.0 - 0.10
                b1_rets.append(r_b1)
                b2_rets.append(r_b2)

            arr1 = np.array(b1_rets, dtype=float)
            arr2 = np.array(b2_rets, dtype=float)
            sh1 = float(np.mean(arr1) / max(np.std(arr1, ddof=1), 1e-6)) if len(arr1) >= 5 else -99.0
            sh2 = float(np.mean(arr2) / max(np.std(arr2, ddof=1), 1e-6)) if len(arr2) >= 5 else -99.0
            b_scan_rows.append({
                "direction": "B_market_neutral",
                "lookback_d": lb_d,
                "rebalance_h": reb_h,
                "n_is_periods": len(arr1),
                "is_b1_mean_pct": round(float(np.mean(arr1)), 3) if len(arr1) else float("nan"),
                "is_b1_sharpe": round(sh1, 3),
                "is_b2_mean_pct": round(float(np.mean(arr2)), 3) if len(arr2) else float("nan"),
                "is_b2_sharpe": round(sh2, 3),
                "is_composite_sharpe": round(0.5 * (sh1 + sh2), 3),
            })

    b_df = pd.DataFrame(b_scan_rows).sort_values("is_composite_sharpe", ascending=False).reset_index(drop=True)
    best_b = b_df.iloc[0]

    pd.concat([a_df, b_df], ignore_index=True).to_csv(HERE / "is_rule_screen_grid.csv", index=False)

    locked = {
        "locked_at_split": "IS (2020-03-01 .. 2025-06-30, zero OOS peeking)",
        "oos_blind_window": "OOS (2025-07-01 .. 2026-10-27)",
        "direction_a": {
            "rule_id": "A1_BTC_BEAR_SHORT_WEAK",
            "btc_gate": ["red_bear", "shock_dump"],
            "lookback_d": int(best_a["lookback_d"]),
            "hold_h": int(best_a["hold_h"]),
            "k": 10,
            "sl_pct": 0.20,
            "min_age_days": 30,
            "liquidity_filter": "top_60pct_14d_turnover",
            "highliq_variant_filter": "top_100_14d_turnover",
            "n_random_control_baskets": 5,
            "is_diag_excess_pct": float(best_a["is_excess_pct"]),
            "is_diag_excess_sharpe": float(best_a["is_excess_sharpe"]),
        },
        "direction_b": {
            "lookback_d": int(best_b["lookback_d"]),
            "rebalance_h": int(best_b["rebalance_h"]),
            "k": 10,
            "sl_pct": 0.25,
            "min_age_days": 30,
            "liquidity_filter": "top_60pct_14d_turnover",
            "arms": [
                {"arm_id": "B1_MN_LONG_TOPK_SHORT_BOTK", "long_leg": "TOP_K_ALTS", "short_leg": "BOT_K_ALTS"},
                {"arm_id": "B2_MN_LONG_BTC_SHORT_BOTK", "long_leg": "BTCUSDT", "short_leg": "BOT_K_ALTS"},
            ],
            "sensitivity_variants": [
                "base_main632_5m",
                "ex_delist30d_top100_5m",
                "debias_main632_1h_novol",
                "debias_all680_1h_novol",
            ],
            "is_diag_b1_sharpe": float(best_b["is_b1_sharpe"]),
            "is_diag_b2_sharpe": float(best_b["is_b2_sharpe"]),
        },
        "direction_c_portfolios": [
            {
                "portfolio_id": "C0_BASE_P1_L3_RISK1.0",
                "description": "Phase 1 baseline L3 only (BTC 4H green cloud long, 1.0% risk/trade, 6 slots, strict margin).",
                "l3_risk_pct": 0.010,
                "s1_risk_pct": 0.0,
                "s1_apply_p3_filter": False,
                "dir_a_gross_x": 0.0,
                "dir_b1_gross_x": 0.0,
                "dir_b2_gross_x": 0.0,
            },
            {
                "portfolio_id": "C1_REGIME_SWITCH_L3_0.6_PLUS_A1_0.5X",
                "description": "Regime-complementary: BTC 4H bull -> Phase 1 L3 (0.6% risk); BTC 4H bear/shock -> Direction A1 weak-alt short (0.5x notional).",
                "l3_risk_pct": 0.006,
                "s1_risk_pct": 0.0,
                "s1_apply_p3_filter": False,
                "dir_a_gross_x": 0.50,
                "dir_b1_gross_x": 0.0,
                "dir_b2_gross_x": 0.0,
            },
            {
                "portfolio_id": "C2_DIVERSIFIED_L3_0.5_PLUS_B2_1.0X",
                "description": "Low-correlation blend: Phase 1 L3 (0.5% risk) + Direction B2 Market-Neutral (0.5x Long BTC + 0.5x Short Bot-K = 1.0x gross).",
                "l3_risk_pct": 0.005,
                "s1_risk_pct": 0.0,
                "s1_apply_p3_filter": False,
                "dir_a_gross_x": 0.0,
                "dir_b1_gross_x": 0.0,
                "dir_b2_gross_x": 1.00,
            },
            {
                "portfolio_id": "C3_DIVERSIFIED_L3_0.5_PLUS_B1_1.0X",
                "description": "Low-correlation blend: Phase 1 L3 (0.5% risk) + Direction B1 Market-Neutral (0.5x Long Top-K + 0.5x Short Bot-K = 1.0x gross).",
                "l3_risk_pct": 0.005,
                "s1_risk_pct": 0.0,
                "s1_apply_p3_filter": False,
                "dir_a_gross_x": 0.0,
                "dir_b1_gross_x": 1.00,
                "dir_b2_gross_x": 0.0,
            },
            {
                "portfolio_id": "C4_P1_L3S1_0.6_WITH_IS_P3_S1_FILTER",
                "description": "De-risked Phase 1 L3+S1 (0.6% risk each) applying ONLY the IS-validated Phase 3 S1 weekday/open-day filter (drop closed days).",
                "l3_risk_pct": 0.006,
                "s1_risk_pct": 0.006,
                "s1_apply_p3_filter": True,
                "dir_a_gross_x": 0.0,
                "dir_b1_gross_x": 0.0,
                "dir_b2_gross_x": 0.0,
            },
        ],
    }
    return locked


def main() -> int:
    t0 = time.time()
    print("=== Phase 4A: 6-Year BTC Regime Asymmetric Transmission & Dispersion Census ===", flush=True)

    # 1. Causal BTC 4H & 1D regimes
    btc4_df = brf.build_causal_btc_regime_4h(
        SHARED / "data_4h/BTCUSDT.npz",
        shock_4h_ret_max=float(REG_PARAMS["shock_4h_ret_max"]),
        shock_24h_ret_max=float(REG_PARAMS["shock_24h_ret_max"]),
        shock_4h_vol_mult_min=float(REG_PARAMS["shock_4h_vol_mult_min"]),
        low_vol_window=int(REG_PARAMS["low_vol_quantile_window_4h"]),
        low_vol_q=float(REG_PARAMS["low_vol_quantile"]),
        low_vol_ema_spread_max=float(REG_PARAMS["low_vol_ema_spread_max"]),
        shock_cooldown_bars=int(REG_PARAMS["shock_episode_cooldown_h"]) // 4,
    )
    btc1d_df = brf.build_causal_btc_regime_1d(SHARED / "data_1h/BTCUSDT.npz")
    # Attach strictly closed prior 1D regime to each 4H bar:
    # - btc_regime_1d: closed at or before bar t close (for trading decisions made at bar t close)
    # - lag_btc_regime_1d: strictly closed at or before bar t OPEN (t - 4H) for zero-endogeneity bar-t Beta census
    btc4_sorted = btc4_df.sort_values("confirmed_ms").copy()
    btc1d_sorted = btc1d_df[["confirmed_ms", "btc_regime_1d", "btc_1d_bull"]].sort_values("confirmed_ms")
    btc4_df = pd.merge_asof(btc4_sorted, btc1d_sorted, on="confirmed_ms", direction="backward")
    btc4_df["bar_open_ms"] = btc4_df["confirmed_ms"] - brf.H4_MS
    lag1d = pd.merge_asof(
        btc4_df[["bar_open_ms"]].sort_values("bar_open_ms"),
        btc1d_sorted.rename(columns={"confirmed_ms": "bar_open_ms", "btc_regime_1d": "lag_btc_regime_1d"})[
            ["bar_open_ms", "lag_btc_regime_1d"]
        ],
        on="bar_open_ms",
        direction="backward",
    )
    btc4_df["lag_btc_regime_1d"] = lag1d["lag_btc_regime_1d"].to_numpy(object)
    btc4_df = btc4_df.drop(columns=["bar_open_ms"])
    btc4_df.to_parquet(HERE / "btc_causal_regimes_4h_1d.parquet", index=False)

    in_st = (btc4_df["confirmed_ms"] >= IS_START_MS) & (btc4_df["confirmed_ms"] < OOS_END_MS)
    print("1. BTC 4H regime counts (2020-03..2026-10-27):", btc4_df.loc[in_st, "btc_regime_4h"].value_counts().to_dict(), flush=True)
    print(
        f"   Shock episodes: dumps={int(btc4_df.loc[in_st, 'is_shock_episode'].sum())}, "
        f"pumps={int(btc4_df.loc[in_st, 'is_pump_episode'].sum())}",
        flush=True,
    )

    # 2. Build 680-coin uniform 4H panel
    print("2. Building gap-safe 680-coin uniform 4H panel & lagged causal features...", flush=True)
    manifest = pd.read_csv(SHARED / "universe_manifest.csv").sort_values(["pool", "symbol"]).reset_index(drop=True)
    panel = build_4h_panel_matrices(manifest, btc4_df)
    cm = panel["cm_grid"]
    btc_idx = panel["btc_idx"]
    r_btc = panel["ret_4h"][:, btc_idx]
    reg4 = panel["btc4"]["btc_regime_4h"].to_numpy(object)
    lag_reg4 = np.r_[["unknown"], reg4[:-1]]
    lag_reg1d = panel["btc4"]["lag_btc_regime_1d"].fillna("unknown").to_numpy(object)

    # 3. Upside/Downside Beta Asymmetry & Cross-Sectional Dispersion Census (main632 vs all680)
    print("3. Computing Upside/Downside Beta Asymmetry & Dispersion (632 main vs 680 debiased)...", flush=True)
    beta_rows: list[dict[str, Any]] = []
    disp_rows: list[dict[str, Any]] = []

    for pool_name in ("main632", "all680"):
        b_masks = compute_bucket_masks_at_bar(panel, pool_name)
        ret4 = panel["ret_4h"]
        ret24 = panel["ret_24h"]

        # Precompute equal-weight bar returns per bucket
        ew_by_bucket: dict[str, np.ndarray] = {}
        for bname, bm in b_masks.items():
            cnt = np.sum(bm, axis=1)
            ew_by_bucket[bname] = np.where(cnt >= 5, np.nansum(np.where(bm, ret4, 0.0), axis=1) / np.maximum(cnt, 1), np.nan)

        # Beta asymmetry across strictly predetermined (t-1 closed) BTC 4H/1D regimes + contemporaneous reference
        for sp_name, sp_mask in (
            ("FULL", (cm >= IS_START_MS) & (cm < OOS_END_MS)),
            ("IS", (cm >= IS_START_MS) & (cm < OOS_START_MS)),
            ("OOS", (cm >= OOS_START_MS) & (cm < OOS_END_MS)),
        ):
            # (a) ALL_ALTS across predetermined BTC 4H/1D regimes (zero bar-t selection endogeneity!)
            for axis, reg_arr, states in (
                ("btc_4h_regime", lag_reg4, ("ALL", "green_bull", "red_bear", "shock_dump", "low_vol_range")),
                ("btc_1d_regime", lag_reg1d, ("green_bull", "red_bear", "shock_dump", "low_vol_range")),
                ("btc_4h_regime_contemp", reg4, ("green_bull", "red_bear", "shock_dump", "low_vol_range")),
            ):
                for st in states:
                    m = sp_mask if st == "ALL" else (sp_mask & (reg_arr == st))
                    res_b = week_cluster_beta_asymmetry(cm[m], r_btc[m], ew_by_bucket["ALL_ALTS"][m], n_boot=2000, seed=SEED)
                    beta_rows.append({
                        "pool": pool_name,
                        "split": sp_name,
                        "axis": axis,
                        "regime": st,
                        "bucket": "ALL_ALTS",
                        **res_b,
                    })
            # (b) Stratification buckets (turnover, listing age, lagged Beta) across predetermined ALL / green_bull / red_bear
            for bname in b_masks:
                if bname == "ALL_ALTS":
                    continue
                for st in ("ALL", "green_bull", "red_bear"):
                    m = sp_mask if st == "ALL" else (sp_mask & (lag_reg4 == st))
                    res_b = week_cluster_beta_asymmetry(cm[m], r_btc[m], ew_by_bucket[bname][m], n_boot=1500, seed=SEED)
                    beta_rows.append({
                        "pool": pool_name,
                        "split": sp_name,
                        "axis": "stratification",
                        "regime": st,
                        "bucket": bname,
                        **res_b,
                    })

        # Cross-sectional Dispersion (4H & 24H) across BTC 4H regimes
        alt_bm = b_masks["ALL_ALTS"]
        n_t = len(cm)
        cs_std_4h = np.full(n_t, np.nan)
        cs_iqr_4h = np.full(n_t, np.nan)
        cs_p90_10_4h = np.full(n_t, np.nan)
        cs_std_24h = np.full(n_t, np.nan)
        cs_iqr_24h = np.full(n_t, np.nan)
        alt_col_mask = (~panel["is_btc"]) & (panel["is_main632"] if pool_name == "main632" else np.ones(len(panel["symbols"]), dtype=bool))
        for t in range(n_t):
            v4 = ret4[t, alt_bm[t]]
            if len(v4) >= 15:
                cs_std_4h[t] = float(np.std(v4)) * 100.0
                q10, q25, q75, q90 = np.percentile(v4, [10.0, 25.0, 75.0, 90.0])
                cs_iqr_4h[t] = float(q75 - q25) * 100.0
                cs_p90_10_4h[t] = float(q90 - q10) * 100.0
            v24 = ret24[t, alt_col_mask]
            v24 = v24[np.isfinite(v24)]
            if len(v24) >= 15:
                cs_std_24h[t] = float(np.std(v24)) * 100.0
                q25_24, q75_24 = np.percentile(v24, [25.0, 75.0])
                cs_iqr_24h[t] = float(q75_24 - q25_24) * 100.0

        for sp_name, sp_mask in (
            ("FULL", (cm >= IS_START_MS) & (cm < OOS_END_MS)),
            ("IS", (cm >= IS_START_MS) & (cm < OOS_START_MS)),
            ("OOS", (cm >= OOS_START_MS) & (cm < OOS_END_MS)),
        ):
            for st in ("ALL", "green_bull", "red_bear", "shock_dump", "low_vol_range"):
                m = sp_mask if st == "ALL" else (sp_mask & (reg4 == st))
                if np.sum(m) < 5:
                    continue
                disp_rows.append({
                    "pool": pool_name,
                    "split": sp_name,
                    "btc_regime_4h": st,
                    "n_bars": int(np.sum(m)),
                    "cs_std_4h_pct": round(float(np.nanmean(cs_std_4h[m])), 3),
                    "cs_iqr_4h_pct": round(float(np.nanmean(cs_iqr_4h[m])), 3),
                    "cs_p90_10_4h_pct": round(float(np.nanmean(cs_p90_10_4h[m])), 3),
                    "cs_std_24h_pct": round(float(np.nanmean(cs_std_24h[m])), 3),
                    "cs_iqr_24h_pct": round(float(np.nanmean(cs_iqr_24h[m])), 3),
                })

    beta_df = pd.DataFrame(beta_rows)
    disp_df = pd.DataFrame(disp_rows)
    beta_df.to_csv(HERE / "beta_asymmetry_census.csv", index=False)
    disp_df.to_csv(HERE / "dispersion_by_regime.csv", index=False)

    # 4. 1H Shock Diffusion Lag Census
    print("4. Computing +1H/+4H/+24H/+72H shock diffusion lags across 680 coins...", flush=True)
    shock_df = run_shock_diffusion_1h_census(panel, manifest)
    shock_df.to_csv(HERE / "shock_diffusion_census.csv", index=False)

    # 5. Strict IS-Only Rule Locking
    print("5. Performing STRICT IS-only minimal rule locking for Directions A, B, and C...", flush=True)
    locked = screen_is_only_rules(panel)
    (HERE / "locked_rules.json").write_text(json.dumps(locked, indent=2, ensure_ascii=False))

    print(f"\n=== Phase 4A Complete in {time.time() - t0:.1f}s! ===", flush=True)
    print("\n--- Headline Beta Asymmetry (FULL, main632 vs all680) ---")
    print(
        beta_df[(beta_df["split"] == "FULL") & (beta_df["axis"] == "btc_4h_regime")][
            ["pool", "regime", "n_bars", "beta_up", "beta_dn", "delta_beta", "delta_ci95_lo", "delta_ci95_hi", "delta_p_two"]
        ].to_string(index=False)
    )
    print("\n--- Headline Stratification Beta Asymmetry (FULL, main632, regime=ALL) ---")
    print(
        beta_df[(beta_df["pool"] == "main632") & (beta_df["split"] == "FULL") & (beta_df["axis"] == "stratification") & (beta_df["regime"] == "ALL")][
            ["bucket", "beta_up", "beta_dn", "delta_beta", "delta_p_two"]
        ].to_string(index=False)
    )
    print("\n--- Headline Dispersion by BTC 4H Regime (FULL) ---")
    print(disp_df[disp_df["split"] == "FULL"].to_string(index=False))
    print("\n--- Locked IS Rules (Directions A & B) ---")
    print(json.dumps({"direction_a": locked["direction_a"], "direction_b": locked["direction_b"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
