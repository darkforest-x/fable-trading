"""Phase 3A: 6-Year America/New_York US-Open Clock Microstructure Census & Strict IS Rule Locking.

Reads the cleaned shared 632-coin 5m/1H dataset and Phase 1 L3/S1 Nautilus results to produce:
  1. Causal 14-day rolling USD turnover tiering strictly closed before NY 00:00 ET (zero lookahead).
  2. Dimension 1: 08:00-13:00 ET 5m-by-5m mean return, abs volatility, range, volume multiple, and
     directional skew across BTC/ETH/SOL, ALL_632_EW, TOP30, MID, TAIL; decomposed by:
       - regular_all vs clean_nyse (ex 08:30 CPI/NFP/PPI & 14:00 FOMC) vs macro_0830 vs fomc_day
         vs nyse_half_day vs nyse_holiday vs weekend vs closed_all placebo
       - pre_etf (2020-03-01 .. 2024-01-10) vs post_etf (2024-01-11 .. 2026-10-27)
  3. Dimension 2: 09:30-10:00 ET Stop-Hunt sweep rates of Asia-Europe (00:00-09:25 ET) highs/lows
     and 10:00-11:30 ET reclaim probabilities across eras, day regimes, and liquidity tiers.
  4. Dimension 3: Asia-Europe (00:00-09:25 ET) vs US open 2h (09:30-11:30 ET) & US full session
     (09:30-16:00 ET) return correlation, OLS slope with day-cluster bootstrap, and bucket tables.
  5. Dimension 4: Cross-tabulation of Phase 1 L3/S1 Nautilus trades and 1H V1.9 touch/break events
     across exact NY sessions & day regimes, with IS-only session filter screening vs matched
     same-month same-direction random equal-count deletion controls + paired cluster bootstrap.
  6. Strict IS-only rule locking into ``locked_rules.json`` for one-shot Phase 3B NautilusTrader
     1.231.0 sealed OOS evaluation.

Run with:
  /Users/zhangzc/.local/bin/nautilus-python experiments/active/exp-us-open-clock-microstructure-20261124-v1/phase3a_microstructure_and_is_lock.py
"""
from __future__ import annotations

import json
import math
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SHARED = ROOT / "experiments/active/exp-trendline4h-fullmarket-20261124-shared"
P1_DIR = ROOT / "experiments/active/exp-trendline4h-l3s1-fullmarket-20261124-v1"
for _p in (HERE, SHARED, ROOT):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import lib_trendline as lt
import ny_clock_calendar as nyc

CFG = json.loads((HERE / "config.json").read_text())
IS_START_MS = int(CFG["splits"]["is_start_ms"])
OOS_START_MS = int(CFG["splits"]["oos_start_ms"])
OOS_END_MS = int(CFG["splits"]["oos_end_ms"])
MAJORS = tuple(CFG["universe"]["majors"])
LIQ_LOOKBACK_DAYS = int(CFG["universe"]["liquidity_lookback_days"])
TOP_TIER_N = int(CFG["universe"]["top_tier_count"])
MID_TIER_N = int(CFG["universe"]["mid_tier_count"])
MIN_AE_BARS = int(CFG["universe"]["min_ae_bars_5m"])
N_BOOT = int(CFG["bootstrap"]["n_boot"])
SEED = int(CFG["bootstrap"]["seed"])

# 60 5-minute slots spanning 08:00 ET .. 12:55 ET (close at 13:00 ET)
N_SLOTS = 60
TIER_NAMES = ("ALL_632_EW", "TIER_TOP30", "TIER_MID", "TIER_TAIL")


def compute_causal_liquidity_tiers(
    symbols: list[str],
    cal_df: pd.DataFrame,
) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """Compute strictly causal 14-day rolling USD turnover tier per (symbol, day_idx).

    For NY date d with midnight ``ny_0000_ms[d]``, uses ONLY completed 1H bars strictly
    closed at or before ``ny_0000_ms[d]`` (``ts_1h + H1_MS <= ny_0000_ms[d]``) within
    the trailing ``LIQ_LOOKBACK_DAYS`` days. Zero lookahead.

    Returns ``(ny_0000_ms, tier_by_symbol)`` where ``tier_by_symbol[sym]`` is an int8
    array of length ``n_days``: 0=inactive/unranked, 1=TOP30, 2=MID(31..150), 3=TAIL(>150).
    """
    n_days = len(cal_df)
    n_syms = len(symbols)
    ny0 = cal_df["ny_0000_ms"].to_numpy(np.int64)
    lookback_ms = LIQ_LOOKBACK_DAYS * 24 * lt.H1_MS
    min_bars = (LIQ_LOOKBACK_DAYS * 24) // 2  # require >= 50% hourly coverage

    turnover_mat = np.full((n_days, n_syms), np.nan, dtype=np.float64)
    for j, sym in enumerate(symbols):
        z = np.load(SHARED / "data_1h" / f"{sym}.npz")
        ts1 = z["ts"]
        if len(ts1) == 0:
            continue
        cm1 = ts1 + lt.H1_MS
        qvol = z["close"] * z["volume"]
        # Prefix sums over completed 1H bars
        csum_q = np.r_[0.0, np.cumsum(np.where(np.isfinite(qvol), qvol, 0.0))]
        idx_hi = np.searchsorted(cm1, ny0, side="right")
        idx_lo = np.searchsorted(cm1, ny0 - lookback_ms, side="right")
        cnt = idx_hi - idx_lo
        tot_q = csum_q[idx_hi] - csum_q[idx_lo]
        ok = (cnt >= min_bars) & (tot_q > 0.0)
        turnover_mat[ok, j] = tot_q[ok]

    tier_mat = np.zeros((n_days, n_syms), dtype=np.int8)
    for d in range(n_days):
        row = turnover_mat[d]
        valid_j = np.flatnonzero(np.isfinite(row))
        if len(valid_j) == 0:
            continue
        order = valid_j[np.argsort(-row[valid_j])]
        for rank_0, j in enumerate(order):
            rank_1 = rank_0 + 1
            if rank_1 <= TOP_TIER_N:
                tier_mat[d, j] = 1
            elif rank_1 <= MID_TIER_N:
                tier_mat[d, j] = 2
            else:
                tier_mat[d, j] = 3

    tier_by_sym = {sym: tier_mat[:, j].copy() for j, sym in enumerate(symbols)}
    return ny0, tier_by_sym


def _worker_scan_symbol_5m(
    task: tuple[
        str,
        np.ndarray,
        np.ndarray,
        np.ndarray,
        np.ndarray,
        np.ndarray,
        np.ndarray,
        np.ndarray,
        np.ndarray,
        np.ndarray,
        bool,
    ],
) -> dict[str, Any]:
    """Scan one main632 symbol's 5m series across all 2,432 NY days."""
    (
        sym, tier_arr, ny_0000, ny_0800, ny_0930, ny_1000, ny_1130, ny_1300, ny_1600,
        _is_half_day, keep_detail,
    ) = task
    n_days = len(ny_0000)

    # Accumulators for 08:00-13:00 ET 60 slots: shape (4 tiers, n_days, 60)
    # tier 0 = ALL_632_EW, 1 = TOP30, 2 = MID, 3 = TAIL
    sum_ret = np.zeros((4, n_days, N_SLOTS), dtype=np.float64)
    sum_abs = np.zeros((4, n_days, N_SLOTS), dtype=np.float64)
    sum_rng = np.zeros((4, n_days, N_SLOTS), dtype=np.float64)
    sum_up = np.zeros((4, n_days, N_SLOTS), dtype=np.float64)
    cnt_bar = np.zeros((4, n_days, N_SLOTS), dtype=np.int32)
    sum_vm = np.zeros((4, n_days, N_SLOTS), dtype=np.float64)
    cnt_vm = np.zeros((4, n_days, N_SLOTS), dtype=np.int32)

    z = np.load(SHARED / "data_5m" / f"{sym}.npz")
    ts = z["ts"]
    keep = (ts + lt.M5_MS) <= OOS_END_MS
    ts = ts[keep]
    if len(ts) < MIN_AE_BARS:
        return {"symbol": sym, "empty": True}

    o = z["open"][keep]
    h = z["high"][keep]
    l = z["low"][keep]
    c = z["close"][keep]
    v = z["volume"][keep]
    n_bars = len(ts)

    # Strictly causal 7-day baseline mean 5m volume prior to ny_0000[d]
    csum_v = np.r_[0.0, np.cumsum(v)]
    v_hi = np.searchsorted(ts, ny_0000, side="left")
    v_lo = np.searchsorted(ts, ny_0000 - 7 * 24 * lt.H1_MS, side="left")
    v_cnt = v_hi - v_lo
    base_vol = np.where(v_cnt >= 500, (csum_v[v_hi] - csum_v[v_lo]) / np.maximum(v_cnt, 1), np.nan)

    # Locate daily window boundaries via vectorized searchsorted
    i_0000 = np.searchsorted(ts, ny_0000, side="left")
    i_0800 = np.searchsorted(ts, ny_0800, side="left")
    i_0930 = np.searchsorted(ts, ny_0930, side="left")
    i_1000 = np.searchsorted(ts, ny_1000, side="left")
    i_1130 = np.searchsorted(ts, ny_1130, side="left")
    i_1300 = np.searchsorted(ts, ny_1300, side="left")
    i_1600 = np.searchsorted(ts, ny_1600, side="left")

    # Daily summary rows for stop-hunt + AE-vs-US + candidate trigger ledger
    daily_rows: list[dict[str, Any]] = []
    # Also store exact major 60-slot arrays if BTC/ETH/SOL
    major_slots: dict[str, np.ndarray] | None = None
    if keep_detail:
        major_slots = {
            "ret": np.full((n_days, N_SLOTS), np.nan, dtype=np.float64),
            "abs": np.full((n_days, N_SLOTS), np.nan, dtype=np.float64),
            "rng": np.full((n_days, N_SLOTS), np.nan, dtype=np.float64),
            "up": np.full((n_days, N_SLOTS), np.nan, dtype=np.float64),
            "vm": np.full((n_days, N_SLOTS), np.nan, dtype=np.float64),
        }

    for d in range(n_days):
        t_code = int(tier_arr[d])
        # 1. Populate 08:00-13:00 ET 5m curve slots
        s0, s1 = int(i_0800[d]), int(i_1300[d])
        if s1 > s0:
            t_seg = ts[s0:s1]
            slots = (t_seg - int(ny_0800[d])) // lt.M5_MS
            ok_s = (slots >= 0) & (slots < N_SLOTS) & ((t_seg - int(ny_0800[d])) % lt.M5_MS == 0)
            if np.any(ok_s):
                sl = slots[ok_s].astype(np.int64)
                idx = np.arange(s0, s1, dtype=np.int64)[ok_s]
                o_s, h_s, l_s, c_s, v_s = o[idx], h[idx], l[idx], c[idx], v[idx]
                ret_bp = (c_s / o_s - 1.0) * 10000.0
                abs_bp = np.abs(ret_bp)
                rng_bp = (h_s - l_s) / o_s * 10000.0
                up_f = (c_s > o_s).astype(np.float64)
                bv = float(base_vol[d])
                has_bv = math.isfinite(bv) and bv > 0.0
                vm_s = (v_s / bv) if has_bv else np.full(len(sl), np.nan, dtype=np.float64)

                # Always accumulate into ALL_632_EW (tier 0)
                sum_ret[0, d, sl] += ret_bp
                sum_abs[0, d, sl] += abs_bp
                sum_rng[0, d, sl] += rng_bp
                sum_up[0, d, sl] += up_f
                cnt_bar[0, d, sl] += 1
                if has_bv:
                    sum_vm[0, d, sl] += vm_s
                    cnt_vm[0, d, sl] += 1

                if t_code in (1, 2, 3):
                    sum_ret[t_code, d, sl] += ret_bp
                    sum_abs[t_code, d, sl] += abs_bp
                    sum_rng[t_code, d, sl] += rng_bp
                    sum_up[t_code, d, sl] += up_f
                    cnt_bar[t_code, d, sl] += 1
                    if has_bv:
                        sum_vm[t_code, d, sl] += vm_s
                        cnt_vm[t_code, d, sl] += 1

                if major_slots is not None:
                    major_slots["ret"][d, sl] = ret_bp
                    major_slots["abs"][d, sl] = abs_bp
                    major_slots["rng"][d, sl] = rng_bp
                    major_slots["up"][d, sl] = up_f
                    if has_bv:
                        major_slots["vm"][d, sl] = vm_s

        # 2. Asia-Europe range (00:00..09:25 ET) & Stop-Hunt (09:30..10:00 -> 10:00..11:30)
        a0, a1 = int(i_0000[d]), int(i_0930[d])
        sw0, sw1 = int(i_0930[d]), int(i_1000[d])
        rc0, rc1 = int(i_1000[d]), int(i_1130[d])
        u13 = int(i_1300[d])
        u16 = int(i_1600[d])

        if (a1 - a0) < MIN_AE_BARS or (sw1 - sw0) != 6 or (rc1 - rc0) < 16:
            continue
        # Verify exact 09:30 ET open bar and 11:25-11:30 ET closing bar exist
        if int(ts[sw0]) != int(ny_0930[d]) or int(ts[rc1 - 1]) != int(ny_1130[d]) - lt.M5_MS:
            continue

        ae_open = float(o[a0])
        ae_close = float(c[a1 - 1])
        ae_high = float(np.max(h[a0:a1]))
        ae_low = float(np.min(l[a0:a1]))
        if ae_open <= 0.0 or ae_low <= 0.0:
            continue
        ae_range_pct = (ae_high - ae_low) / ae_open * 100.0
        ret_ae_bp = (ae_close / ae_open - 1.0) * 10000.0

        us_open_px = float(o[sw0])
        sw_high = float(np.max(h[sw0:sw1]))
        sw_low = float(np.min(l[sw0:sw1]))
        sweep_up = sw_high > ae_high
        sweep_dn = sw_low < ae_low
        sweep_up_only = sweep_up and (not sweep_dn)
        sweep_dn_only = sweep_dn and (not sweep_up)
        sweep_both = sweep_up and sweep_dn

        # Reclaim metrics over 10:00-11:30 ET (bars with open in [10:00, 11:25])
        rc_closes = c[rc0:rc1]
        reclaim_up_any = bool(np.any(rc_closes < ae_high)) if sweep_up else False
        reclaim_up_1130 = bool(rc_closes[-1] < ae_high) if sweep_up else False
        reclaim_dn_any = bool(np.any(rc_closes > ae_low)) if sweep_dn else False
        reclaim_dn_1130 = bool(rc_closes[-1] > ae_low) if sweep_dn else False

        ret_us2h_bp = (float(rc_closes[-1]) / us_open_px - 1.0) * 10000.0
        ret_us1300_bp = (
            (float(c[u13 - 1]) / us_open_px - 1.0) * 10000.0
            if (u13 > sw0 and int(ts[u13 - 1]) == int(ny_1300[d]) - lt.M5_MS)
            else float("nan")
        )
        ret_usfull_bp = (
            (float(c[u16 - 1]) / us_open_px - 1.0) * 10000.0
            if (u16 > sw0 and int(ts[u16 - 1]) == int(ny_1600[d]) - lt.M5_MS)
            else float("nan")
        )

        # Causal reclaim entry check for Phase 3B Stop-Hunt strategy candidates:
        # Check bars closing at 10:00, 10:05, 10:10, 10:15 ET (bar indices sw1-1, sw1, sw1+1, sw1+2)
        # Strictly causal: known_sw_high / known_sw_low uses ONLY bars up to and including entry bar!
        sh_short_entry_ms = -1
        sh_short_entry_px = float("nan")
        sh_short_known_hi = float("nan")
        if sweep_up_only:
            # First check 09:55 bar (closes 10:00 ET) then 10:00, 10:05, 10:10 bars (close 10:05, 10:10, 10:15 ET)
            for k_idx in range(sw1 - 1, min(sw1 + 3, n_bars)):
                if int(ts[k_idx]) > int(ny_1000[d]) + 2 * lt.M5_MS:
                    break
                if float(c[k_idx]) < ae_high:
                    sh_short_entry_ms = int(ts[k_idx]) + lt.M5_MS
                    sh_short_entry_px = float(c[k_idx])
                    sh_short_known_hi = float(np.max(h[sw0: k_idx + 1]))
                    break

        sh_long_entry_ms = -1
        sh_long_entry_px = float("nan")
        sh_long_known_lo = float("nan")
        if sweep_dn_only:
            for k_idx in range(sw1 - 1, min(sw1 + 3, n_bars)):
                if int(ts[k_idx]) > int(ny_1000[d]) + 2 * lt.M5_MS:
                    break
                if float(c[k_idx]) > ae_low:
                    sh_long_entry_ms = int(ts[k_idx]) + lt.M5_MS
                    sh_long_entry_px = float(c[k_idx])
                    sh_long_known_lo = float(np.min(l[sw0: k_idx + 1]))
                    break

        daily_rows.append({
            "day_idx": d,
            "symbol": sym,
            "tier": t_code,
            "ae_open": ae_open,
            "ae_high": ae_high,
            "ae_low": ae_low,
            "ae_range_pct": ae_range_pct,
            "ret_ae_bp": ret_ae_bp,
            "ret_us2h_bp": ret_us2h_bp,
            "ret_us1300_bp": ret_us1300_bp,
            "ret_usfull_bp": ret_usfull_bp,
            "sweep_up": sweep_up,
            "sweep_dn": sweep_dn,
            "sweep_up_only": sweep_up_only,
            "sweep_dn_only": sweep_dn_only,
            "sweep_both": sweep_both,
            "reclaim_up_any": reclaim_up_any,
            "reclaim_up_1130": reclaim_up_1130,
            "reclaim_dn_any": reclaim_dn_any,
            "reclaim_dn_1130": reclaim_dn_1130,
            "sh_short_entry_ms": sh_short_entry_ms,
            "sh_short_entry_px": sh_short_entry_px,
            "sh_short_known_hi": sh_short_known_hi,
            "sh_long_entry_ms": sh_long_entry_ms,
            "sh_long_entry_px": sh_long_entry_px,
            "sh_long_known_lo": sh_long_known_lo,
        })

    return {
        "symbol": sym,
        "empty": False,
        "sum_ret": sum_ret,
        "sum_abs": sum_abs,
        "sum_rng": sum_rng,
        "sum_up": sum_up,
        "cnt_bar": cnt_bar,
        "sum_vm": sum_vm,
        "cnt_vm": cnt_vm,
        "major_slots": major_slots,
        "daily_rows": daily_rows,
    }


def day_cluster_bootstrap_mean(
    vals: np.ndarray,
    *,
    n_boot: int = N_BOOT,
    seed: int = SEED,
) -> dict[str, float | int]:
    """One-sample day-level bootstrap mean, 95% CI, and two-sided p-value (H0: mean = 0)."""
    x = vals[np.isfinite(vals)]
    n = len(x)
    if n < 2:
        return {"n": n, "mean": float(np.mean(x)) if n == 1 else float("nan"), "ci95_lo": float("nan"), "ci95_hi": float("nan"), "p_two_sided": float("nan")}
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n, size=(n_boot, n))
    bmeans = x[idx].mean(axis=1)
    lo, hi = np.percentile(bmeans, [2.5, 97.5])
    p_pos = float(np.mean(bmeans <= 0.0))
    p_neg = float(np.mean(bmeans >= 0.0))
    p_two = min(1.0, 2.0 * min(p_pos, p_neg))
    return {
        "n": n,
        "mean": round(float(np.mean(x)), 4),
        "ci95_lo": round(float(lo), 4),
        "ci95_hi": round(float(hi), 4),
        "p_two_sided": round(p_two, 4),
    }


def two_sample_day_bootstrap_diff(
    x_raw: np.ndarray,
    y_raw: np.ndarray,
    *,
    n_boot: int = N_BOOT,
    seed: int = SEED,
) -> dict[str, float | int]:
    """Two-sample day-level bootstrap diff (mean(x) - mean(y)), 95% CI, two-sided p."""
    x = x_raw[np.isfinite(x_raw)]
    y = y_raw[np.isfinite(y_raw)]
    if len(x) < 2 or len(y) < 2:
        return {"n_x": len(x), "n_y": len(y), "diff": float("nan"), "ci95_lo": float("nan"), "ci95_hi": float("nan"), "p_two_sided": float("nan")}
    rng = np.random.default_rng(seed)
    bx = x[rng.integers(0, len(x), size=(n_boot, len(x)))].mean(axis=1)
    by = y[rng.integers(0, len(y), size=(n_boot, len(y)))].mean(axis=1)
    bd = bx - by
    lo, hi = np.percentile(bd, [2.5, 97.5])
    p_two = min(1.0, 2.0 * min(float(np.mean(bd <= 0.0)), float(np.mean(bd >= 0.0))))
    return {
        "n_x": len(x),
        "n_y": len(y),
        "diff": round(float(np.mean(x) - np.mean(y)), 4),
        "ci95_lo": round(float(lo), 4),
        "ci95_hi": round(float(hi), 4),
        "p_two_sided": round(p_two, 4),
    }


def day_cluster_corr_and_ols(
    x_raw: np.ndarray,
    y_raw: np.ndarray,
    *,
    n_boot: int = N_BOOT,
    seed: int = SEED,
) -> dict[str, float | int]:
    """Compute Pearson r, Spearman rho, OLS slope beta(y on x), and day-bootstrap 95% CI & p."""
    ok = np.isfinite(x_raw) & np.isfinite(y_raw)
    x = x_raw[ok]
    y = y_raw[ok]
    n = len(x)
    if n < 10 or float(np.std(x)) < 1e-12 or float(np.std(y)) < 1e-12:
        return {
            "n_days": n, "pearson_r": float("nan"), "spearman_rho": float("nan"),
            "ols_beta": float("nan"), "beta_ci95_lo": float("nan"), "beta_ci95_hi": float("nan"),
            "beta_p_two": float("nan"),
        }
    pearson_r = float(np.corrcoef(x, y)[0, 1])
    rx = pd.Series(x).rank().to_numpy(float)
    ry = pd.Series(y).rank().to_numpy(float)
    spearman_rho = float(np.corrcoef(rx, ry)[0, 1])
    xc = x - x.mean()
    yc = y - y.mean()
    beta = float(np.dot(xc, yc) / max(np.dot(xc, xc), 1e-12))

    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n, size=(n_boot, n))
    xb = x[idx]
    yb = y[idx]
    xbc = xb - xb.mean(axis=1, keepdims=True)
    ybc = yb - yb.mean(axis=1, keepdims=True)
    betas = np.sum(xbc * ybc, axis=1) / np.maximum(np.sum(xbc * xbc, axis=1), 1e-12)
    lo, hi = np.percentile(betas, [2.5, 97.5])
    p_two = min(1.0, 2.0 * min(float(np.mean(betas <= 0.0)), float(np.mean(betas >= 0.0))))
    return {
        "n_days": n,
        "pearson_r": round(pearson_r, 4),
        "spearman_rho": round(spearman_rho, 4),
        "ols_beta": round(beta, 4),
        "beta_ci95_lo": round(float(lo), 4),
        "beta_ci95_hi": round(float(hi), 4),
        "beta_p_two": round(p_two, 4),
    }


def matched_random_deletion_test(
    df: pd.DataFrame,
    drop_mask: np.ndarray,
    *,
    value_col: str = "net_r",
    n_mc: int = 2000,
    seed: int = SEED,
) -> dict[str, Any]:
    """Test whether dropping ``drop_mask`` beats deleting the exact same count per (month, side) at random.

    Also computes paired day- and week-cluster bootstrap comparing kept vs dropped trades
    (or filter delta = kept_mean - full_mean).
    """
    n_all = len(df)
    n_drop = int(np.sum(drop_mask))
    n_keep = n_all - n_drop
    if n_all < 10 or n_drop == 0 or n_keep == 0:
        return {
            "n_all": n_all, "n_drop": n_drop, "n_keep": n_keep,
            "full_mean_r": float("nan"), "kept_mean_r": float("nan"), "dropped_mean_r": float("nan"),
            "delta_keep_vs_full_r": float("nan"), "rand_del_mean_r": float("nan"),
            "excess_vs_rand_del_r": float("nan"), "rand_del_ci95_lo": float("nan"),
            "rand_del_ci95_hi": float("nan"), "rand_del_p_one": float("nan"),
            "day_boot_delta_p": float("nan"), "week_boot_delta_p": float("nan"),
        }

    vals = df[value_col].to_numpy(float)
    full_mean = float(np.mean(vals))
    kept_mean = float(np.mean(vals[~drop_mask]))
    drop_mean = float(np.mean(vals[drop_mask]))
    obs_delta = kept_mean - full_mean

    # Group by (UTC YYYY-MM, side) and delete the exact same count inside every stratum
    dt = pd.to_datetime(df["confirm_close_ms"].to_numpy(np.int64), unit="ms", utc=True)
    ym = dt.strftime("%Y-%m").to_numpy(object)
    sides = df["side"].to_numpy(np.int64)
    strata: list[tuple[np.ndarray, int]] = []
    stratum_keys = pd.Series([f"{m}|{s}" for m, s in zip(ym, sides)])
    for grp_idx in stratum_keys.groupby(stratum_keys).groups.values():
        g_arr = np.asarray(grp_idx, dtype=np.int64)
        k_drop = int(np.sum(drop_mask[g_arr]))
        if k_drop > 0:
            strata.append((g_arr, k_drop))

    rng = np.random.default_rng(seed)
    total_sum = float(np.sum(vals))
    rand_kept_means = np.empty(n_mc, dtype=np.float64)
    for m in range(n_mc):
        drop_sum = 0.0
        for g_arr, k_drop in strata:
            if k_drop == len(g_arr):
                drop_sum += float(np.sum(vals[g_arr]))
            else:
                pick = rng.choice(g_arr, size=k_drop, replace=False)
                drop_sum += float(np.sum(vals[pick]))
        rand_kept_means[m] = (total_sum - drop_sum) / float(n_keep)

    excess_arr = kept_mean - rand_kept_means
    ci_lo, ci_hi = np.percentile(excess_arr, [2.5, 97.5])
    # One-sided p-value: H0: kept_mean <= rand_kept_mean
    p_rand = float(np.mean(rand_kept_means >= kept_mean))

    # Day- and week-cluster bootstrap on (kept_mean - full_mean)
    cluster_p: dict[str, float] = {}
    for cname in ("day", "week"):
        if cname == "day":
            cid = dt.strftime("%Y-%m-%d").to_numpy(object)
        else:
            iso = dt.isocalendar()
            cid = (iso["year"].astype(str) + "-W" + iso["week"].astype(str).str.zfill(2)).to_numpy(object)
        tmp = pd.DataFrame({
            "cid": cid,
            "v_all": vals,
            "v_keep": np.where(~drop_mask, vals, 0.0),
            "c_all": 1.0,
            "c_keep": (~drop_mask).astype(float),
        })
        g = tmp.groupby("cid").sum()
        va = g["v_all"].to_numpy(float)
        vk = g["v_keep"].to_numpy(float)
        ca = g["c_all"].to_numpy(float)
        ck = g["c_keep"].to_numpy(float)
        nc = len(g)
        if nc < 2:
            cluster_p[cname] = float("nan")
        else:
            bidx = rng.integers(0, nc, size=(N_BOOT, nc))
            b_full = va[bidx].sum(axis=1) / np.maximum(ca[bidx].sum(axis=1), 1.0)
            ck_sum = ck[bidx].sum(axis=1)
            b_keep = np.where(ck_sum > 0, vk[bidx].sum(axis=1) / np.maximum(ck_sum, 1.0), b_full)
            b_delta = b_keep - b_full
            cluster_p[cname] = round(float(np.mean(b_delta <= 0.0)), 4)

    return {
        "n_all": n_all,
        "n_drop": n_drop,
        "n_keep": n_keep,
        "drop_share_pct": round(n_drop / n_all * 100.0, 2),
        "full_mean_r": round(full_mean, 4),
        "kept_mean_r": round(kept_mean, 4),
        "dropped_mean_r": round(drop_mean, 4),
        "delta_keep_vs_full_r": round(obs_delta, 4),
        "rand_del_mean_r": round(float(np.mean(rand_kept_means)), 4),
        "excess_vs_rand_del_r": round(kept_mean - float(np.mean(rand_kept_means)), 4),
        "rand_del_ci95_lo": round(float(ci_lo), 4),
        "rand_del_ci95_hi": round(float(ci_hi), 4),
        "rand_del_p_one": round(p_rand, 4),
        "day_boot_delta_p": cluster_p["day"],
        "week_boot_delta_p": cluster_p["week"],
    }


def compute_v19_1h_ny_session_census(cal_df: pd.DataFrame) -> pd.DataFrame:
    """Cross-tabulate shared V1.9 1H touch/break events across exact NY sessions (forward 4H/24H/72H)."""
    ev1 = pd.read_parquet(SHARED / "v19_events_1h_main632.parquet")
    ev1 = (
        ev1[(ev1["confirmed_ms"] >= IS_START_MS) & (ev1["confirmed_ms"] < OOS_END_MS)]
        .copy()
        .reset_index(drop=True)
    )
    ev1["split"] = np.where(ev1["confirmed_ms"] < OOS_START_MS, "IS", "OOS")

    # Compute forward 4H / 24H / 72H raw log/simple returns from 1H close per symbol (gap-checked)
    ret4 = np.full(len(ev1), np.nan, dtype=np.float64)
    ret24 = np.full(len(ev1), np.nan, dtype=np.float64)
    ret72 = np.full(len(ev1), np.nan, dtype=np.float64)

    for sym, grp in ev1.groupby("symbol"):
        z = np.load(SHARED / "data_1h" / f"{sym}.npz")
        cm1 = z["ts"] + lt.H1_MS
        c1 = z["close"]
        idx_map = {int(t): i for i, t in enumerate(cm1)}
        for row_i, cm_val in zip(grp.index.to_numpy(np.int64), grp["confirmed_ms"].to_numpy(np.int64)):
            i0 = idx_map.get(int(cm_val))
            if i0 is None or c1[i0] <= 0.0:
                continue
            p0 = float(c1[i0])
            for h_step, arr in ((4, ret4), (24, ret24), (72, ret72)):
                j = i0 + h_step
                if j < len(cm1) and int(cm1[j]) == int(cm_val) + h_step * lt.H1_MS and int(cm1[j]) <= OOS_END_MS:
                    arr[row_i] = (float(c1[j]) / p0 - 1.0) * 10000.0

    ev1["fwd_4h_bp"] = ret4
    ev1["fwd_24h_bp"] = ret24
    ev1["fwd_72h_bp"] = ret72

    ny_tags = nyc.classify_timestamps_ny(ev1["confirmed_ms"].to_numpy(np.int64), cal_df)
    ev1 = pd.concat([ev1.reset_index(drop=True), ny_tags.reset_index(drop=True)], axis=1)

    rows: list[dict[str, Any]] = []
    for sp in ("IS", "OOS", "FULL"):
        sub_sp = ev1 if sp == "FULL" else ev1[ev1["split"] == sp]
        for kind in sorted(sub_sp["kind"].unique()):
            sub_k = sub_sp[sub_sp["kind"] == kind]
            for sess in (
                "asia_1900_0200", "europe_0200_0800", "pre_us_0800_0930",
                "us_open_0930_1130", "us_mid_1130_1600", "us_after_1600_1900",
            ):
                g = sub_k[sub_k["ny_session"] == sess]
                if g.empty:
                    continue
                # Day-level equal-weight mean for 24h return
                day_r24 = g.groupby("ny_date")["fwd_24h_bp"].mean().to_numpy(float)
                b24 = day_cluster_bootstrap_mean(day_r24, n_boot=1000, seed=SEED)
                rows.append({
                    "split": sp,
                    "event_kind": kind,
                    "ny_session": sess,
                    "n_events": len(g),
                    "n_days": int(g["ny_date"].nunique()),
                    "fwd_4h_mean_bp": round(float(g["fwd_4h_bp"].mean()), 2),
                    "fwd_24h_mean_bp": round(float(g["fwd_24h_bp"].mean()), 2),
                    "fwd_72h_mean_bp": round(float(g["fwd_72h_bp"].mean()), 2),
                    "fwd_24h_day_eq_bp": b24["mean"],
                    "fwd_24h_day_p_two": b24["p_two_sided"],
                    "fwd_24h_up_pct": round(float((g["fwd_24h_bp"] > 0).mean() * 100.0), 2),
                })
    return pd.DataFrame(rows)


def main() -> int:
    t0 = time.time()
    workers = min(8, os.cpu_count() or 4)
    print(f"=== Phase 3A: 6-Year US-Open Clock Microstructure Census & IS Lock (workers={workers}) ===", flush=True)

    # 1. Build & validate exact NY calendar
    cal_df = nyc.build_ny_calendar(
        "2020-03-01", "2026-10-27",
        shared_cal_path=SHARED / "us_open_calendar_ny.parquet",
    )
    cal_df.to_parquet(HERE / "ny_calendar_enriched.parquet", index=False)
    n_days = len(cal_df)
    print(
        f"1. Enriched NY calendar: {n_days} days (IS={(cal_df['split']=='IS').sum()}, "
        f"OOS={(cal_df['split']=='OOS').sum()}, clean_nyse={(cal_df['is_clean_nyse_day']).sum()}, "
        f"macro_0830={(cal_df['is_macro_0830']).sum()}, fomc={(cal_df['is_fomc']).sum()}, "
        f"half_day={(cal_df['is_nyse_half_day']).sum()}, holiday={(cal_df['is_nyse_holiday']).sum()})",
        flush=True,
    )

    # 2. Causal 14d liquidity tiers for 632 main symbols
    manifest = pd.read_csv(SHARED / "universe_manifest.csv")
    syms_632 = sorted(manifest.loc[manifest["pool"] == "main632", "symbol"].tolist())
    assert len(syms_632) == 632
    print("2. Computing strictly causal 14-day rolling turnover tiers (632 coins)...", flush=True)
    _, tier_by_sym = compute_causal_liquidity_tiers(syms_632, cal_df)

    # 3. Parallel 5m scan across all 632 coins
    print(f"3. Scanning 632 coins 5m bars across {n_days} NY days...", flush=True)
    ny_0000 = cal_df["ny_0000_ms"].to_numpy(np.int64)
    ny_0800 = cal_df["ny_0800_ms"].to_numpy(np.int64)
    ny_0930 = cal_df["ny_0930_ms"].to_numpy(np.int64)
    ny_1000 = cal_df["ny_1000_ms"].to_numpy(np.int64)
    ny_1130 = cal_df["ny_1130_ms"].to_numpy(np.int64)
    ny_1300 = cal_df["ny_1300_ms"].to_numpy(np.int64)
    ny_1600 = cal_df["ny_1600_ms"].to_numpy(np.int64)
    is_half = cal_df["is_nyse_half_day"].to_numpy(bool)

    tasks = [
        (
            sym, tier_by_sym[sym], ny_0000, ny_0800, ny_0930, ny_1000, ny_1130, ny_1300, ny_1600,
            is_half, sym in MAJORS,
        )
        for sym in syms_632
    ]

    tot_ret = np.zeros((4, n_days, N_SLOTS), dtype=np.float64)
    tot_abs = np.zeros((4, n_days, N_SLOTS), dtype=np.float64)
    tot_rng = np.zeros((4, n_days, N_SLOTS), dtype=np.float64)
    tot_up = np.zeros((4, n_days, N_SLOTS), dtype=np.float64)
    tot_cnt = np.zeros((4, n_days, N_SLOTS), dtype=np.int64)
    tot_vm = np.zeros((4, n_days, N_SLOTS), dtype=np.float64)
    tot_vcnt = np.zeros((4, n_days, N_SLOTS), dtype=np.int64)

    major_slot_map: dict[str, dict[str, np.ndarray]] = {}
    all_daily_rows: list[dict[str, Any]] = []

    with ProcessPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_worker_scan_symbol_5m, t) for t in tasks]
        for done, fut in enumerate(as_completed(futs), start=1):
            res = fut.result()
            if res["empty"]:
                continue
            tot_ret += res["sum_ret"]
            tot_abs += res["sum_abs"]
            tot_rng += res["sum_rng"]
            tot_up += res["sum_up"]
            tot_cnt += res["cnt_bar"]
            tot_vm += res["sum_vm"]
            tot_vcnt += res["cnt_vm"]
            if res["major_slots"] is not None:
                major_slot_map[res["symbol"]] = res["major_slots"]
            all_daily_rows.extend(res["daily_rows"])
            if done % 150 == 0 or done == len(futs):
                print(f"   Scanned {done}/{len(futs)} coins ({time.time() - t0:.1f}s)", flush=True)

    # Convert pooled accumulators to strict daily cross-sectional equal-weight matrices
    group_mats: dict[str, dict[str, np.ndarray]] = {}
    for sym in MAJORS:
        group_mats[sym] = major_slot_map[sym]
    for ti, tname in enumerate(TIER_NAMES):
        c_ok = tot_cnt[ti] > 0
        v_ok = tot_vcnt[ti] > 0
        group_mats[tname] = {
            "ret": np.where(c_ok, tot_ret[ti] / np.maximum(tot_cnt[ti], 1), np.nan),
            "abs": np.where(c_ok, tot_abs[ti] / np.maximum(tot_cnt[ti], 1), np.nan),
            "rng": np.where(c_ok, tot_rng[ti] / np.maximum(tot_cnt[ti], 1), np.nan),
            "up": np.where(c_ok, tot_up[ti] / np.maximum(tot_cnt[ti], 1), np.nan),
            "vm": np.where(v_ok, tot_vm[ti] / np.maximum(tot_vcnt[ti], 1), np.nan),
        }

    # -----------------------------------------------------------------------
    # Dimension 1: 08:00-13:00 ET 5m-by-5m curve across day regimes & eras
    # -----------------------------------------------------------------------
    print("4. Aggregating Dimension 1 (08:00-13:00 ET 5m microstructure curves)...", flush=True)
    regime_masks: dict[str, np.ndarray] = {
        "nyse_open_all": cal_df["is_nyse_open"].to_numpy(bool),
        "regular_full": cal_df["is_nyse_regular_full"].to_numpy(bool),
        "clean_nyse": cal_df["is_clean_nyse_day"].to_numpy(bool),
        "macro_0830": (cal_df["is_nyse_open"] & cal_df["is_macro_0830"]).to_numpy(bool),
        "fomc_day": (cal_df["is_nyse_open"] & cal_df["is_fomc"]).to_numpy(bool),
        "nyse_half_day": cal_df["is_nyse_half_day"].to_numpy(bool),
        "nyse_holiday_wkday": cal_df["is_nyse_holiday"].to_numpy(bool),
        "weekend": cal_df["is_weekend"].to_numpy(bool),
        "closed_all": (~cal_df["is_nyse_open"]).to_numpy(bool),
    }
    era_masks: dict[str, np.ndarray] = {
        "FULL": np.ones(n_days, dtype=bool),
        "pre_etf": (cal_df["etf_era"] == "pre_etf").to_numpy(bool),
        "post_etf": (cal_df["etf_era"] == "post_etf").to_numpy(bool),
        "IS": (cal_df["split"] == "IS").to_numpy(bool),
        "OOS": (cal_df["split"] == "OOS").to_numpy(bool),
    }

    slot_labels = [f"{8 + (s * 5) // 60:02d}:{(s * 5) % 60:02d}" for s in range(N_SLOTS)]
    curve_rows: list[dict[str, Any]] = []
    for gname, mats in group_mats.items():
        for ename, emask in era_masks.items():
            for rname, rmask in regime_masks.items():
                m = emask & rmask
                nd = int(np.sum(m))
                if nd == 0:
                    continue
                ret_m = mats["ret"][m]
                abs_m = mats["abs"][m]
                rng_m = mats["rng"][m]
                up_m = mats["up"][m]
                vm_m = mats["vm"][m]
                for s in range(N_SLOTS):
                    rv = ret_m[:, s]
                    rv_ok = rv[np.isfinite(rv)]
                    if len(rv_ok) == 0:
                        continue
                    av = abs_m[:, s]
                    gv = rng_m[:, s]
                    uv = up_m[:, s]
                    vv = vm_m[:, s]
                    mean_r = float(np.mean(rv_ok))
                    std_r = float(np.std(rv_ok, ddof=1)) if len(rv_ok) > 1 else float("nan")
                    skew_r = (
                        float(np.mean(((rv_ok - mean_r) / std_r) ** 3))
                        if (len(rv_ok) > 2 and math.isfinite(std_r) and std_r > 1e-12)
                        else float("nan")
                    )
                    curve_rows.append({
                        "group": gname,
                        "era": ename,
                        "day_regime": rname,
                        "slot_idx": s,
                        "et_time": slot_labels[s],
                        "n_days": len(rv_ok),
                        "mean_ret_bp": round(mean_r, 3),
                        "std_ret_bp": round(std_r, 3) if math.isfinite(std_r) else float("nan"),
                        "mean_abs_ret_bp": round(float(np.nanmean(av)), 3),
                        "mean_range_bp": round(float(np.nanmean(gv)), 3),
                        "up_pct": round(float(np.nanmean(uv) * 100.0), 2),
                        "skew": round(skew_r, 3) if math.isfinite(skew_r) else float("nan"),
                        "mean_vol_mult": round(float(np.nanmean(vv)), 3) if np.any(np.isfinite(vv)) else float("nan"),
                    })
    curve_df = pd.DataFrame(curve_rows)
    curve_df.to_csv(HERE / "curve_5m_0800_1300.csv", index=False)

    # Disentanglement headline summary (key windows: 08:30-08:35, 09:30-09:35, 09:30-10:00, 09:30-11:30)
    disentangle_rows: list[dict[str, Any]] = []
    win_defs = [
        ("macro_0830_5m", slice(6, 7)),
        ("open_0930_5m", slice(18, 19)),
        ("open_0930_1000_30m", slice(18, 24)),
        ("open_0930_1130_2h", slice(18, 42)),
    ]
    for gname in ("BTCUSDT", "ETHUSDT", "SOLUSDT", "ALL_632_EW", "TIER_TOP30", "TIER_TAIL"):
        mats = group_mats[gname]
        for ename in ("FULL", "pre_etf", "post_etf", "IS", "OOS"):
            em = era_masks[ename]
            for wname, slc in win_defs:
                # Per-day window sum return, mean abs vol, mean vol mult (gap-safe without empty-slice warnings)
                r_sl = mats["ret"][:, slc]
                a_sl = mats["abs"][:, slc]
                v_sl = mats["vm"][:, slc]
                r_cnt = np.sum(np.isfinite(r_sl), axis=1)
                a_cnt = np.sum(np.isfinite(a_sl), axis=1)
                v_cnt = np.sum(np.isfinite(v_sl), axis=1)
                w_ret = np.where(r_cnt > 0, np.nansum(r_sl, axis=1) / np.maximum(r_cnt, 1) * (slc.stop - slc.start), np.nan)
                w_abs = np.where(a_cnt > 0, np.nansum(a_sl, axis=1) / np.maximum(a_cnt, 1), np.nan)
                w_vm = np.where(v_cnt > 0, np.nansum(v_sl, axis=1) / np.maximum(v_cnt, 1), np.nan)
                c_mask = em & regime_masks["clean_nyse"]
                cl_mask = em & regime_masks["closed_all"]
                m_mask = em & regime_masks["macro_0830"]
                h_mask = em & regime_masks["nyse_half_day"]
                d_abs_clean_vs_closed = two_sample_day_bootstrap_diff(w_abs[c_mask], w_abs[cl_mask], n_boot=2000, seed=SEED)
                d_vm_clean_vs_closed = two_sample_day_bootstrap_diff(w_vm[c_mask], w_vm[cl_mask], n_boot=2000, seed=SEED + 1)
                d_abs_macro_vs_clean = two_sample_day_bootstrap_diff(w_abs[m_mask], w_abs[c_mask], n_boot=2000, seed=SEED + 2)
                d_ret_clean = day_cluster_bootstrap_mean(w_ret[c_mask], n_boot=2000, seed=SEED + 3)
                disentangle_rows.append({
                    "group": gname,
                    "era": ename,
                    "window": wname,
                    "n_clean": int(np.sum(c_mask)),
                    "n_closed": int(np.sum(cl_mask)),
                    "n_macro": int(np.sum(m_mask)),
                    "n_half": int(np.sum(h_mask)),
                    "clean_mean_ret_bp": d_ret_clean["mean"],
                    "clean_ret_p_two": d_ret_clean["p_two_sided"],
                    "clean_abs_bp": round(float(np.nanmean(w_abs[c_mask])), 3),
                    "closed_abs_bp": round(float(np.nanmean(w_abs[cl_mask])), 3),
                    "macro_abs_bp": round(float(np.nanmean(w_abs[m_mask])), 3) if np.sum(m_mask) else float("nan"),
                    "half_abs_bp": round(float(np.nanmean(w_abs[h_mask])), 3) if np.sum(h_mask) else float("nan"),
                    "abs_diff_clean_vs_closed": d_abs_clean_vs_closed["diff"],
                    "abs_diff_clean_vs_closed_p": d_abs_clean_vs_closed["p_two_sided"],
                    "abs_diff_macro_vs_clean": d_abs_macro_vs_clean["diff"],
                    "abs_diff_macro_vs_clean_p": d_abs_macro_vs_clean["p_two_sided"],
                    "clean_vol_mult": round(float(np.nanmean(w_vm[c_mask])), 3),
                    "closed_vol_mult": round(float(np.nanmean(w_vm[cl_mask])), 3),
                    "macro_vol_mult": round(float(np.nanmean(w_vm[m_mask])), 3) if np.sum(m_mask) else float("nan"),
                    "half_vol_mult": round(float(np.nanmean(w_vm[h_mask])), 3) if np.sum(h_mask) else float("nan"),
                    "vm_diff_clean_vs_closed": d_vm_clean_vs_closed["diff"],
                    "vm_diff_clean_vs_closed_p": d_vm_clean_vs_closed["p_two_sided"],
                })
    disentangle_df = pd.DataFrame(disentangle_rows)
    disentangle_df.to_csv(HERE / "clock_disentanglement_summary.csv", index=False)

    # -----------------------------------------------------------------------
    # Build daily coin-level panel for Dimensions 2 & 3 + Phase 3B signals
    # -----------------------------------------------------------------------
    print("5. Building daily panel for Stop-Hunt (Dim 2) & AE-vs-US (Dim 3)...", flush=True)
    daily_df = pd.DataFrame(all_daily_rows)
    cal_meta = cal_df[[
        "ny_date", "weekday", "is_nyse_open", "is_nyse_regular_full", "is_nyse_holiday",
        "is_nyse_half_day", "is_weekend", "is_macro_0830", "is_fomc", "is_clean_nyse_day",
        "day_regime", "etf_era", "split", "ny_0930_ms", "ny_1130_ms", "ny_1300_ms", "ny_1600_ms",
    ]].copy()
    cal_meta["day_idx"] = np.arange(len(cal_meta), dtype=np.int64)
    daily_df = daily_df.merge(cal_meta, on="day_idx", how="left")
    daily_df.to_parquet(HERE / "daily_coin_microstructure_632.parquet", index=False)

    # Helper to extract daily equal-weight series for each group
    def _group_daily_df(gname: str) -> pd.DataFrame:
        if gname in MAJORS:
            sub = daily_df[daily_df["symbol"] == gname].copy()
            return sub
        if gname == "ALL_632_EW":
            sub = daily_df
        elif gname == "TIER_TOP30":
            sub = daily_df[daily_df["tier"] == 1]
        elif gname == "TIER_MID":
            sub = daily_df[daily_df["tier"] == 2]
        elif gname == "TIER_TAIL":
            sub = daily_df[daily_df["tier"] == 3]
        else:
            raise ValueError(gname)

        # Conditional reclaim rates per day across coins that actually swept that day
        agg = sub.groupby("day_idx").agg(
            n_coins=("symbol", "count"),
            ae_range_pct=("ae_range_pct", "mean"),
            ret_ae_bp=("ret_ae_bp", "mean"),
            ret_us2h_bp=("ret_us2h_bp", "mean"),
            ret_us1300_bp=("ret_us1300_bp", "mean"),
            ret_usfull_bp=("ret_usfull_bp", "mean"),
            sweep_up=("sweep_up", "mean"),
            sweep_dn=("sweep_dn", "mean"),
            sweep_up_only=("sweep_up_only", "mean"),
            sweep_dn_only=("sweep_dn_only", "mean"),
            sweep_both=("sweep_both", "mean"),
            n_sw_up=("sweep_up", "sum"),
            n_sw_dn=("sweep_dn", "sum"),
            n_rec_up_any=("reclaim_up_any", "sum"),
            n_rec_up_1130=("reclaim_up_1130", "sum"),
            n_rec_dn_any=("reclaim_dn_any", "sum"),
            n_rec_dn_1130=("reclaim_dn_1130", "sum"),
        ).reset_index()
        agg["rec_up_any_rate"] = np.where(agg["n_sw_up"] > 0, agg["n_rec_up_any"] / agg["n_sw_up"], np.nan)
        agg["rec_up_1130_rate"] = np.where(agg["n_sw_up"] > 0, agg["n_rec_up_1130"] / agg["n_sw_up"], np.nan)
        agg["rec_dn_any_rate"] = np.where(agg["n_sw_dn"] > 0, agg["n_rec_dn_any"] / agg["n_sw_dn"], np.nan)
        agg["rec_dn_1130_rate"] = np.where(agg["n_sw_dn"] > 0, agg["n_rec_dn_1130"] / agg["n_sw_dn"], np.nan)
        return agg.merge(cal_meta, on="day_idx", how="left")

    # -----------------------------------------------------------------------
    # Dimension 2: Stop-Hunt Sweep & Reclaim Table
    # -----------------------------------------------------------------------
    sh_rows: list[dict[str, Any]] = []
    ae_corr_rows: list[dict[str, Any]] = []
    ae_bucket_rows: list[dict[str, Any]] = []

    all_groups = list(MAJORS) + list(TIER_NAMES)
    for gname in all_groups:
        gdf = _group_daily_df(gname)
        is_single = gname in MAJORS

        for ename in ("FULL", "pre_etf", "post_etf", "IS", "OOS"):
            if ename == "FULL":
                ge = gdf
            elif ename in ("pre_etf", "post_etf"):
                ge = gdf[gdf["etf_era"] == ename]
            else:
                ge = gdf[gdf["split"] == ename]

            for rname, cond_fn in (
                ("nyse_open_all", lambda x: x["is_nyse_open"]),
                ("clean_nyse", lambda x: x["is_clean_nyse_day"]),
                ("macro_0830", lambda x: x["is_nyse_open"] & x["is_macro_0830"]),
                ("fomc_day", lambda x: x["is_nyse_open"] & x["is_fomc"]),
                ("nyse_half_day", lambda x: x["is_nyse_half_day"]),
                ("closed_all", lambda x: ~x["is_nyse_open"]),
            ):
                gr = ge[cond_fn(ge)]
                if len(gr) < 5:
                    continue
                if is_single:
                    sw_up_rate = float(gr["sweep_up"].mean() * 100.0)
                    sw_dn_rate = float(gr["sweep_dn"].mean() * 100.0)
                    sw_both_rate = float(gr["sweep_both"].mean() * 100.0)
                    up_sub = gr[gr["sweep_up"]]
                    dn_sub = gr[gr["sweep_dn"]]
                    rec_up_any = float(up_sub["reclaim_up_any"].mean() * 100.0) if len(up_sub) else float("nan")
                    rec_up_1130 = float(up_sub["reclaim_up_1130"].mean() * 100.0) if len(up_sub) else float("nan")
                    rec_dn_any = float(dn_sub["reclaim_dn_any"].mean() * 100.0) if len(dn_sub) else float("nan")
                    rec_dn_1130 = float(dn_sub["reclaim_dn_1130"].mean() * 100.0) if len(dn_sub) else float("nan")
                    n_up_days = len(up_sub)
                    n_dn_days = len(dn_sub)
                else:
                    sw_up_rate = float(gr["sweep_up"].mean() * 100.0)
                    sw_dn_rate = float(gr["sweep_dn"].mean() * 100.0)
                    sw_both_rate = float(gr["sweep_both"].mean() * 100.0)
                    rec_up_any = float(gr["rec_up_any_rate"].mean() * 100.0)
                    rec_up_1130 = float(gr["rec_up_1130_rate"].mean() * 100.0)
                    rec_dn_any = float(gr["rec_dn_any_rate"].mean() * 100.0)
                    rec_dn_1130 = float(gr["rec_dn_1130_rate"].mean() * 100.0)
                    n_up_days = int(gr["rec_up_any_rate"].notna().sum())
                    n_dn_days = int(gr["rec_dn_any_rate"].notna().sum())

                sh_rows.append({
                    "group": gname,
                    "era": ename,
                    "day_regime": rname,
                    "n_days": len(gr),
                    "mean_ae_range_pct": round(float(gr["ae_range_pct"].mean()), 3),
                    "sweep_up_pct": round(sw_up_rate, 2),
                    "sweep_dn_pct": round(sw_dn_rate, 2),
                    "sweep_both_pct": round(sw_both_rate, 2),
                    "n_sweep_up_days": n_up_days,
                    "reclaim_up_any_pct": round(rec_up_any, 2) if math.isfinite(rec_up_any) else float("nan"),
                    "reclaim_up_1130_pct": round(rec_up_1130, 2) if math.isfinite(rec_up_1130) else float("nan"),
                    "n_sweep_dn_days": n_dn_days,
                    "reclaim_dn_any_pct": round(rec_dn_any, 2) if math.isfinite(rec_dn_any) else float("nan"),
                    "reclaim_dn_1130_pct": round(rec_dn_1130, 2) if math.isfinite(rec_dn_1130) else float("nan"),
                })

                # Dimension 3: AE vs US 2h, US 13:00 (early-close benchmark), and US Full correlations & OLS
                c2h = day_cluster_corr_and_ols(
                    gr["ret_ae_bp"].to_numpy(float), gr["ret_us2h_bp"].to_numpy(float), n_boot=2000, seed=SEED,
                )
                c1300 = day_cluster_corr_and_ols(
                    gr["ret_ae_bp"].to_numpy(float), gr["ret_us1300_bp"].to_numpy(float), n_boot=2000, seed=SEED + 5,
                )
                cfull = day_cluster_corr_and_ols(
                    gr["ret_ae_bp"].to_numpy(float), gr["ret_usfull_bp"].to_numpy(float), n_boot=2000, seed=SEED + 10,
                )
                ae_corr_rows.append({
                    "group": gname,
                    "era": ename,
                    "day_regime": rname,
                    "n_days": len(gr),
                    "ae_mean_bp": round(float(gr["ret_ae_bp"].mean()), 2),
                    "us2h_mean_bp": round(float(gr["ret_us2h_bp"].mean()), 2),
                    "us1300_mean_bp": round(float(gr["ret_us1300_bp"].mean()), 2),
                    "usfull_mean_bp": round(float(gr["ret_usfull_bp"].mean()), 2),
                    "us2h_pearson_r": c2h["pearson_r"],
                    "us2h_spearman_rho": c2h["spearman_rho"],
                    "us2h_ols_beta": c2h["ols_beta"],
                    "us2h_beta_ci95_lo": c2h["beta_ci95_lo"],
                    "us2h_beta_ci95_hi": c2h["beta_ci95_hi"],
                    "us2h_beta_p_two": c2h["beta_p_two"],
                    "us1300_ols_beta": c1300["ols_beta"],
                    "us1300_beta_p_two": c1300["beta_p_two"],
                    "usfull_pearson_r": cfull["pearson_r"],
                    "usfull_spearman_rho": cfull["spearman_rho"],
                    "usfull_ols_beta": cfull["ols_beta"],
                    "usfull_beta_ci95_lo": cfull["beta_ci95_lo"],
                    "usfull_beta_ci95_hi": cfull["beta_ci95_hi"],
                    "usfull_beta_p_two": cfull["beta_p_two"],
                })

        # Dimension 3 Buckets using fixed IS quintile cutpoints (zero OOS leakage!)
        is_open = gdf[(gdf["split"] == "IS") & (gdf["is_nyse_open"])]
        qs = np.nanpercentile(is_open["ret_ae_bp"].to_numpy(float), [20, 40, 60, 80])
        bins = [-1e9, float(qs[0]), float(qs[1]), float(qs[2]), float(qs[3]), 1e9]
        blabels = ["Q1_BigDrop", "Q2_Drop", "Q3_Flat", "Q4_Rise", "Q5_BigRise"]
        gdf_b = gdf.copy()
        gdf_b["ae_bucket"] = pd.cut(gdf_b["ret_ae_bp"], bins=bins, labels=blabels)
        for ename in ("FULL", "pre_etf", "post_etf", "IS", "OOS"):
            if ename == "FULL":
                ge = gdf_b
            elif ename in ("pre_etf", "post_etf"):
                ge = gdf_b[gdf_b["etf_era"] == ename]
            else:
                ge = gdf_b[gdf_b["split"] == ename]
            for rname, cond_fn in (("nyse_open_all", lambda x: x["is_nyse_open"]), ("clean_nyse", lambda x: x["is_clean_nyse_day"]), ("closed_all", lambda x: ~x["is_nyse_open"])):
                gr = ge[cond_fn(ge)]
                for bl in blabels:
                    gb = gr[gr["ae_bucket"] == bl]
                    if len(gb) < 3:
                        continue
                    b2h = day_cluster_bootstrap_mean(gb["ret_us2h_bp"].to_numpy(float), n_boot=1500, seed=SEED)
                    bfull = day_cluster_bootstrap_mean(gb["ret_usfull_bp"].to_numpy(float), n_boot=1500, seed=SEED + 5)
                    ae_bucket_rows.append({
                        "group": gname,
                        "era": ename,
                        "day_regime": rname,
                        "ae_bucket": bl,
                        "n_days": len(gb),
                        "ae_mean_bp": round(float(gb["ret_ae_bp"].mean()), 2),
                        "us2h_mean_bp": b2h["mean"],
                        "us2h_ci95_lo": b2h["ci95_lo"],
                        "us2h_ci95_hi": b2h["ci95_hi"],
                        "us2h_p_two": b2h["p_two_sided"],
                        "us2h_up_pct": round(float((gb["ret_us2h_bp"] > 0).mean() * 100.0), 2),
                        "usfull_mean_bp": bfull["mean"],
                        "usfull_ci95_lo": bfull["ci95_lo"],
                        "usfull_ci95_hi": bfull["ci95_hi"],
                        "usfull_p_two": bfull["p_two_sided"],
                    })

    sh_df = pd.DataFrame(sh_rows)
    ae_corr_df = pd.DataFrame(ae_corr_rows)
    ae_bucket_df = pd.DataFrame(ae_bucket_rows)
    sh_df.to_csv(HERE / "stophunt_rates_summary.csv", index=False)
    ae_corr_df.to_csv(HERE / "ae_vs_us_correlation.csv", index=False)
    ae_bucket_df.to_csv(HERE / "ae_vs_us_buckets.csv", index=False)

    # -----------------------------------------------------------------------
    # Dimension 4: Phase 1 L3/S1 & 1H V1.9 NY Session Cross-Analysis
    # -----------------------------------------------------------------------
    print("6. Cross-analyzing Phase 1 L3/S1 Nautilus results & 1H V1.9 events by NY session...", flush=True)
    p1 = pd.read_parquet(P1_DIR / "results_632_5m.parquet")
    p1_main = p1[
        (
            ((p1["scenario"] == "L3_1h_break_btc_bull_long") & (p1["exit_arm"] == "L3_h1_cloud_240h"))
            | ((p1["scenario"] == "S1_4h_break_reclaim_short") & (p1["exit_arm"] == "S1_tp5r_336h") & (p1["path_mode"] == "OHLC"))
        )
    ].copy().reset_index(drop=True)
    p1_ny = nyc.classify_timestamps_ny(p1_main["confirm_close_ms"].to_numpy(np.int64), cal_df)
    p1_main = pd.concat([p1_main, p1_ny], axis=1)

    p1_sess_rows: list[dict[str, Any]] = []
    for scen in ("L3_1h_break_btc_bull_long", "S1_4h_break_reclaim_short"):
        ctrl_kind = "control_btc_bull" if scen.startswith("L3") else "control_uncond"
        for sp in ("IS", "OOS", "FULL"):
            sub = p1_main[p1_main["scenario"] == scen]
            if sp != "FULL":
                sub = sub[sub["split"] == sp]
            sig_all = sub[sub["kind"] == "signal"]
            ctrl_all = sub[sub["kind"] == ctrl_kind]

            # Break down by NY session and by day regime; pair each signal strictly against its
            # own matched same-month controls via group_id (do NOT filter ctrl_all by session!)
            slices: list[tuple[str, str, Any]] = []
            for sess in (
                "asia_1900_0200", "europe_0200_0800", "pre_us_0800_0930",
                "us_open_0930_1130", "us_mid_1130_1600", "us_after_1600_1900",
            ):
                slices.append(("ny_session", sess, sig_all["ny_session"] == sess))
            for reg_lbl, fn in (
                ("clean_nyse", lambda d: d["is_clean_nyse_day"].astype("boolean").fillna(False).to_numpy(bool)),
                ("macro_or_fomc", lambda d: (d["is_macro_0830"].astype("boolean").fillna(False).to_numpy(bool) | d["is_fomc"].astype("boolean").fillna(False).to_numpy(bool)) & d["is_nyse_open"].astype("boolean").fillna(False).to_numpy(bool)),
                ("closed_all", lambda d: ~d["is_nyse_open"].astype("boolean").fillna(False).to_numpy(bool)),
                ("nyse_half_day", lambda d: d["is_nyse_half_day"].astype("boolean").fillna(False).to_numpy(bool)),
            ):
                slices.append(("day_regime", reg_lbl, fn(sig_all)))

            for axis, bucket, sm in slices:
                sg = sig_all[sm]
                if sg.empty:
                    continue
                net_r = sg["net_r"].to_numpy(float)
                wins = net_r[net_r > 0]
                losses = net_r[net_r <= 0]
                pf = float(wins.sum() / abs(losses.sum())) if len(losses) and abs(losses.sum()) > 1e-12 else float("inf")
                cb_day = lt.paired_cluster_bootstrap_diff_ci(sg, ctrl_all, cluster="day", n_boot=1500, seed=SEED)
                cb_wk = lt.paired_cluster_bootstrap_diff_ci(sg, ctrl_all, cluster="week", n_boot=1500, seed=SEED + 1)
                p1_sess_rows.append({
                    "scenario": scen,
                    "split": sp,
                    "axis": axis,
                    "bucket": bucket,
                    "n_sig": len(sg),
                    "n_days": int(sg["ny_date"].nunique()),
                    "win_pct": round(float((net_r > 0).mean() * 100.0), 2),
                    "pf": round(pf, 3) if math.isfinite(pf) else 999.0,
                    "mean_net_r": round(float(np.mean(net_r)), 4),
                    "sum_net_r": round(float(np.sum(net_r)), 2),
                    "mean_net_bp": round(float(sg["net_notional_bp"].mean()), 2),
                    "excess_vs_ctrl_r": cb_day["paired_mean"],
                    "day_ci95_lo": cb_day["ci95_lo"],
                    "day_ci95_hi": cb_day["ci95_hi"],
                    "day_p_one": cb_day["p_one_sided"],
                    "wk_p_one": cb_wk["p_one_sided"],
                })
    p1_sess_df = pd.DataFrame(p1_sess_rows)
    p1_sess_df.to_csv(HERE / "phase1_ny_session_crosscheck.csv", index=False)

    v19_1h_df = compute_v19_1h_ny_session_census(cal_df)
    v19_1h_df.to_csv(HERE / "v19_1h_ny_session_census.csv", index=False)

    # -----------------------------------------------------------------------
    # STRICT IS-ONLY RULE LOCKING (NEVER inspect OOS to choose rules!)
    # -----------------------------------------------------------------------
    print("7. Performing STRICT IS-only rule locking (zero OOS peeking)...", flush=True)

    # 7A. Screen physical NY session filters strictly on IS for L3 and S1
    is_filter_screen: list[dict[str, Any]] = []
    locked_filters: list[dict[str, Any]] = []
    physical_filter_defs = [
        ("drop_us_open_0930_1130", lambda d: (d["ny_session"] == "us_open_0930_1130").to_numpy(bool)),
        ("drop_us_open_plus_pre_0800_1130", lambda d: d["ny_session"].isin(["pre_us_0800_0930", "us_open_0930_1130"]).to_numpy(bool)),
        ("drop_macro_or_fomc_open_day", lambda d: (d["is_macro_0830"].astype("boolean").fillna(False).to_numpy(bool) | d["is_fomc"].astype("boolean").fillna(False).to_numpy(bool)) & d["is_nyse_open"].astype("boolean").fillna(False).to_numpy(bool)),
        ("drop_nyse_closed_weekend_hol", lambda d: ~d["is_nyse_open"].astype("boolean").fillna(False).to_numpy(bool)),
        ("drop_asia_1900_0200", lambda d: (d["ny_session"] == "asia_1900_0200").to_numpy(bool)),
        ("drop_europe_0200_0800", lambda d: (d["ny_session"] == "europe_0200_0800").to_numpy(bool)),
    ]
    for scen in ("L3_1h_break_btc_bull_long", "S1_4h_break_reclaim_short"):
        sig_is = p1_main[(p1_main["scenario"] == scen) & (p1_main["kind"] == "signal") & (p1_main["split"] == "IS")].reset_index(drop=True)
        best_cand: dict[str, Any] | None = None
        for fname, fn in physical_filter_defs:
            dmask = fn(sig_is)
            res_f = matched_random_deletion_test(sig_is, dmask, n_mc=2000, seed=SEED)
            row = {"scenario": scen, "filter_id": fname, "split": "IS", **res_f}
            is_filter_screen.append(row)
            # Lock the single strongest IS candidate per scenario (even if marginal, we still test it OOS honestly)
            if best_cand is None or row["excess_vs_rand_del_r"] > best_cand["excess_vs_rand_del_r"]:
                best_cand = row
        if best_cand is not None:
            locked_filters.append({
                "scenario": scen,
                "filter_id": best_cand["filter_id"],
                "is_excess_vs_rand_del_r": best_cand["excess_vs_rand_del_r"],
                "is_rand_del_p_one": best_cand["rand_del_p_one"],
                "is_day_boot_delta_p": best_cand["day_boot_delta_p"],
                "is_week_boot_delta_p": best_cand["week_boot_delta_p"],
                "is_passed_p05": bool(best_cand["rand_del_p_one"] < 0.05 and best_cand["day_boot_delta_p"] < 0.05),
            })
    pd.DataFrame(is_filter_screen).to_csv(HERE / "phase1_filter_is_screen.csv", index=False)

    # 7B. Lock AE-vs-US direction rule strictly from IS correlation sign & IS P80 threshold
    ae_is_btc = ae_corr_df[(ae_corr_df["group"] == "BTCUSDT") & (ae_corr_df["era"] == "IS") & (ae_corr_df["day_regime"] == "nyse_open_all")].iloc[0]
    ae_is_all = ae_corr_df[(ae_corr_df["group"] == "ALL_632_EW") & (ae_corr_df["era"] == "IS") & (ae_corr_df["day_regime"] == "nyse_open_all")].iloc[0]
    # Direction sign chosen strictly on IS: +1 = momentum continuation, -1 = mean reversion
    ae_dir_majors = 1 if float(ae_is_btc["us2h_ols_beta"]) >= 0.0 else -1
    ae_dir_top30 = 1 if float(ae_is_all["us2h_ols_beta"]) >= 0.0 else -1
    # Threshold strictly from IS |ret_ae_bp| 75th percentile on nyse_open_all
    is_maj_ae = daily_df[(daily_df["split"] == "IS") & (daily_df["is_nyse_open"]) & (daily_df["symbol"].isin(MAJORS))]["ret_ae_bp"].abs().to_numpy(float)
    is_top_ae = daily_df[(daily_df["split"] == "IS") & (daily_df["is_nyse_open"]) & (daily_df["tier"] == 1)]["ret_ae_bp"].abs().to_numpy(float)
    thr_ae_majors_bp = round(float(np.nanpercentile(is_maj_ae, 75)), 1)
    thr_ae_top30_bp = round(float(np.nanpercentile(is_top_ae, 75)), 1)

    # Lock Stop-Hunt minimal pre-registered candidates (no OOS peeking, no custom matching engine!)
    locked_rules = {
        "locked_at_split": "IS (2020-03-01 .. 2025-06-30)",
        "oos_blind_window": "OOS (2025-07-01 .. 2026-10-27)",
        "stophunt_candidates": [
            {
                "strategy_id": "P3_SH_SHORT_TP2R_MAJORS",
                "universe": "MAJORS",
                "side": -1,
                "day_filter": "nyse_open_all",
                "min_ae_range_pct": 0.8,
                "stop_buffer_frac": 0.002,
                "min_stop_frac": 0.004,
                "max_stop_frac": 0.05,
                "target_mode": "fixed_2r",
                "target_r": 2.0,
                "max_exit_et": "16:00",
                "rationale": "Pre-registered Stop-Hunt fade short on BTC/ETH/SOL: 09:30-10:00 ET single-side sweep above Asia-Europe high, causal 5m close reclaim inside 10:00-10:15 ET, stop above known sweep high + 20bp, 2R maker TP or 16:00 ET close.",
            },
            {
                "strategy_id": "P3_SH_LONG_TP2R_MAJORS",
                "universe": "MAJORS",
                "side": 1,
                "day_filter": "nyse_open_all",
                "min_ae_range_pct": 0.8,
                "stop_buffer_frac": 0.002,
                "min_stop_frac": 0.004,
                "max_stop_frac": 0.05,
                "target_mode": "fixed_2r",
                "target_r": 2.0,
                "max_exit_et": "16:00",
                "rationale": "Mirror Stop-Hunt fade long on BTC/ETH/SOL after 09:30-10:00 ET single-side sweep below Asia-Europe low and causal 5m reclaim.",
            },
            {
                "strategy_id": "P3_SH_SHORT_TP2R_TOP30",
                "universe": "TIER_TOP30",
                "side": -1,
                "day_filter": "nyse_open_all",
                "min_ae_range_pct": 1.0,
                "stop_buffer_frac": 0.002,
                "min_stop_frac": 0.004,
                "max_stop_frac": 0.05,
                "target_mode": "fixed_2r",
                "target_r": 2.0,
                "max_exit_et": "16:00",
                "rationale": "Liquid Top-30 causal turnover tier Stop-Hunt fade short (OHLC/OLHC tested in NautilusTrader).",
            },
            {
                "strategy_id": "P3_SH_LONG_TP2R_TOP30",
                "universe": "TIER_TOP30",
                "side": 1,
                "day_filter": "nyse_open_all",
                "min_ae_range_pct": 1.0,
                "stop_buffer_frac": 0.002,
                "min_stop_frac": 0.004,
                "max_stop_frac": 0.05,
                "target_mode": "fixed_2r",
                "target_r": 2.0,
                "max_exit_et": "16:00",
                "rationale": "Liquid Top-30 causal turnover tier Stop-Hunt fade long.",
            },
            {
                "strategy_id": "P3_SH_BOTH_MIDPOINT_MAJORS",
                "universe": "MAJORS",
                "side": 0,
                "day_filter": "clean_nyse",
                "min_ae_range_pct": 0.8,
                "stop_buffer_frac": 0.002,
                "min_stop_frac": 0.004,
                "max_stop_frac": 0.05,
                "target_mode": "ae_midpoint",
                "target_r": None,
                "max_exit_et": "11:30",
                "rationale": "Clean NYSE days (ex macro/FOMC): Stop-Hunt fade to Asia-Europe range midpoint or 11:30 ET close.",
            },
        ],
        "ae_us_direction_candidates": [
            {
                "strategy_id": "P3_AE_US2H_MAJORS",
                "universe": "MAJORS",
                "direction_sign": ae_dir_majors,
                "direction_label": "continuation" if ae_dir_majors == 1 else "reversion",
                "is_btc_ols_beta": float(ae_is_btc["us2h_ols_beta"]),
                "is_btc_beta_p": float(ae_is_btc["us2h_beta_p_two"]),
                "abs_ret_ae_min_bp": thr_ae_majors_bp,
                "day_filter": "nyse_open_all",
                "sl_pct": 0.05,
                "exit_et": "11:30",
            },
            {
                "strategy_id": "P3_AE_US2H_TOP30",
                "universe": "TIER_TOP30",
                "direction_sign": ae_dir_top30,
                "direction_label": "continuation" if ae_dir_top30 == 1 else "reversion",
                "is_all632_ols_beta": float(ae_is_all["us2h_ols_beta"]),
                "is_all632_beta_p": float(ae_is_all["us2h_beta_p_two"]),
                "abs_ret_ae_min_bp": thr_ae_top30_bp,
                "day_filter": "nyse_open_all",
                "sl_pct": 0.05,
                "exit_et": "11:30",
            },
        ],
        "phase1_ny_session_filters": locked_filters,
    }
    (HERE / "locked_rules.json").write_text(json.dumps(locked_rules, indent=2, ensure_ascii=False))

    print(f"\n=== Phase 3A Complete in {time.time() - t0:.1f}s! ===", flush=True)
    print("Headline Disentanglement (BTCUSDT FULL):")
    print(
        disentangle_df[(disentangle_df["group"] == "BTCUSDT") & (disentangle_df["era"] == "FULL")][
            ["window", "clean_abs_bp", "closed_abs_bp", "macro_abs_bp", "half_abs_bp", "clean_vol_mult", "closed_vol_mult", "abs_diff_clean_vs_closed_p"]
        ].to_string(index=False)
    )
    print("\nHeadline Stop-Hunt Rates (BTCUSDT & ALL_632_EW, clean_nyse vs closed_all):")
    print(
        sh_df[
            (sh_df["group"].isin(["BTCUSDT", "ALL_632_EW"]))
            & (sh_df["era"].isin(["pre_etf", "post_etf"]))
            & (sh_df["day_regime"].isin(["clean_nyse", "closed_all"]))
        ][["group", "era", "day_regime", "n_days", "sweep_up_pct", "reclaim_up_any_pct", "reclaim_up_1130_pct", "sweep_dn_pct", "reclaim_dn_any_pct", "reclaim_dn_1130_pct"]].to_string(index=False)
    )
    print("\nLocked IS rules summary:")
    print(json.dumps({"ae_us_direction_candidates": locked_rules["ae_us_direction_candidates"], "phase1_ny_session_filters": locked_rules["phase1_ny_session_filters"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
