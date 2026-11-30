"""Phase 4B (SINGLE-SHOT SEALED OOS BLIND TEST): NautilusTrader 1.231.0 evaluation of
Directions A (BTC-bear short weak alts), B (Market-neutral Long Top-K/BTC + Short Bot-K),
and C (Cross-Phase IS-locked portfolio ablations against the 35% MTM DD red line).

Reads ``locked_rules.json`` (frozen strictly on IS in Phase 4A — NEVER modified after seeing OOS).
ALL trade PnL, stop-outs, and OKX Lv1 real fees are produced once by NautilusTrader 1.231.0.

Run with:
  /Users/zhangzc/.local/bin/nautilus-python experiments/active/exp-btc-regime-alt-dispersion-20261124-v1/phase4b_oos_nautilus_eval.py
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
P3_DIR = ROOT / "experiments/active/exp-us-open-clock-microstructure-20261124-v1"
for _p in (HERE, SHARED, P3_DIR, ROOT):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import btc_regime_features as brf
import lib_trendline as lt
import ny_clock_calendar as nyc
import phase4a_regime_study_and_is_lock as p4a

from yoyo.layers.l3_backtest.nautilus_independent import ExitPolicy, run_native

CFG = json.loads((HERE / "config.json").read_text())
IS_START_MS = int(CFG["splits"]["is_start_ms"])
OOS_START_MS = int(CFG["splits"]["oos_start_ms"])
OOS_END_MS = int(CFG["splits"]["oos_end_ms"])
MAKER_FEE = float(CFG["costs"]["maker_fee"])
TAKER_FEE = float(CFG["costs"]["taker_fee"])
SLIP_GRID = [float(x) for x in CFG["costs"]["slippage_grid_bp"]]
EXTREME_SHORT_FUND_GRID = [float(x) for x in CFG["costs"]["extreme_short_funding_8h_bp"]]
N_BOOT = int(CFG["bootstrap"]["n_boot"])
SEED = int(CFG["bootstrap"]["seed"])

HORIZON_STOP_5M = ExitPolicy(
    trail_arm_r=1e6,
    trail_atr_multiple=4.0,
    opposite_hour_exit=False,
    round_trip_cost=0.0,
    fill_maker_fee=MAKER_FEE,
    fill_taker_fee=TAKER_FEE,
)

# Nautilus 1H close-market execution requires opposite_hour_exit=True & hour_exit_from_entry=True;
# passing an all-zero hour array disables opposite-hour exits while trail_arm_r=1e6 matches HORIZON_STOP_5M.
HORIZON_STOP_1H = ExitPolicy(
    trail_arm_r=1e6,
    trail_atr_multiple=4.0,
    opposite_hour_exit=True,
    hour_exit_from_entry=True,
    round_trip_cost=0.0,
    fill_maker_fee=MAKER_FEE,
    fill_taker_fee=TAKER_FEE,
)


def compute_hedge_mtm_dd(
    legs_df: pd.DataFrame,
    px_lookup: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]],
    *,
    step_ms: int = lt.H1_MS,
    init_eq: float = 1000.0,
    return_curve: bool = False,
) -> dict[str, Any]:
    """Compute strict multi-leg portfolio MTM equity & drawdown on a uniform 1H or 5m grid.

    Properly nets simultaneous long & short legs at every grid tick:
      - ``mtm_close_dd_pct``: mark-to-market at bar close (plus opening fees/slip & accrued funding)
      - ``mtm_comove_worst_dd_pct``: worst of two synchronous market-wide intrabar shocks
        (all coins at bar ``low`` vs all coins at bar ``high``) & close
      - ``mtm_decoupled_worst_dd_pct``: strict lower-bound worst case where every long hits bar
        ``low`` while every short simultaneously hits bar ``high`` (decoupled adverse tail).
    """
    if legs_df.empty:
        return {
            "mtm_close_dd_pct": 0.0,
            "mtm_comove_worst_dd_pct": 0.0,
            "mtm_decoupled_worst_dd_pct": 0.0,
            "mtm_close_dt": "",
            "mtm_comove_dt": "",
            "mtm_decoupled_dt": "",
            "final_eq": round(float(init_eq), 2),
        }

    t_min = (int(legs_df["entry_ms"].min()) // step_ms) * step_ms
    t_max = ((int(legs_df["exit_ms"].max()) + step_ms - 1) // step_ms) * step_ms
    grid = np.arange(t_min, t_max + step_ms, step_ms, dtype=np.int64)
    n_grid = len(grid)

    exit_grid_ms = ((legs_df["exit_ms"].to_numpy(np.int64) + step_ms - 1) // step_ms) * step_ms
    exit_idx = np.clip((exit_grid_ms - t_min) // step_ms, 0, n_grid - 1)
    r_delta = np.zeros(n_grid, dtype=np.float64)
    np.add.at(r_delta, exit_idx, legs_df["pnl_u"].to_numpy(float))
    realized = init_eq + np.cumsum(r_delta)

    unreal_close = np.zeros(n_grid, dtype=np.float64)
    unreal_all_lo = np.zeros(n_grid, dtype=np.float64)
    unreal_all_hi = np.zeros(n_grid, dtype=np.float64)
    unreal_decoupled = np.zeros(n_grid, dtype=np.float64)

    for r in legs_df.itertuples(index=False):
        em = int(r.entry_ms)
        xm = int(r.exit_ms)
        side = int(r.side)
        entry = float(r.entry)
        stop = float(r.stop)
        notional = float(r.notional)
        margin = float(r.margin)
        ec = float(r.entry_cost_u)
        fu = float(r.fund_u_total)
        pnl_u = float(r.pnl_u)

        i_entry = int((em - t_min) // step_ms)
        if 0 <= i_entry < n_grid and em == grid[i_entry] and xm > em:
            unreal_close[i_entry] -= ec
            unreal_all_lo[i_entry] -= ec
            unreal_all_hi[i_entry] -= ec
            unreal_decoupled[i_entry] -= ec

        first_open_t = (em // step_ms + 1) * step_ms
        last_open_t = ((xm - 1) // step_ms) * step_ms
        cm_s, lo_s, hi_s, cl_s = px_lookup[str(r.symbol)]

        if first_open_t <= last_open_t:
            i0 = int((first_open_t - t_min) // step_ms)
            i1 = int((last_open_t - t_min) // step_ms) + 1
            sub_grid = grid[i0:i1]
            pos = np.searchsorted(cm_s, sub_grid)
            valid = (pos < len(cm_s)) & (cm_s[np.minimum(pos, len(cm_s) - 1)] == sub_grid)
            if np.any(valid):
                g_idx = i0 + np.flatnonzero(valid)
                p_idx = pos[valid]
                frac = np.clip((sub_grid[valid] - em) / max(1.0, float(xm - em)), 0.0, 1.0)
                acc = ec + frac * fu

                # Cap prices at protective stop for adverse side
                lo_eff = np.maximum(lo_s[p_idx], stop) if side == 1 else lo_s[p_idx]
                hi_eff = hi_s[p_idx] if side == 1 else np.minimum(hi_s[p_idx], stop)
                adv_px = lo_eff if side == 1 else hi_eff

                p_cl = np.maximum(-margin, notional * side * (cl_s[p_idx] - entry) / entry - acc)
                p_lo = np.maximum(-margin, notional * side * (lo_eff - entry) / entry - acc)
                p_hi = np.maximum(-margin, notional * side * (hi_eff - entry) / entry - acc)
                p_ad = np.maximum(-margin, np.minimum(p_cl, notional * side * (adv_px - entry) / entry - acc))

                unreal_close[g_idx] += p_cl
                unreal_all_lo[g_idx] += p_lo
                unreal_all_hi[g_idx] += p_hi
                unreal_decoupled[g_idx] += p_ad

        # Closing boundary bar extra adverse check
        # For synchronous co-move shocks (all_lo / all_hi), accumulate signed (b_px - pnl_u)
        # across all legs closing in the same hour so simultaneous long & short legs properly
        # net against each other instead of truncating profitable hedge offsets to zero.
        # Outer eq_comove = min(eq_c, eq_lo, eq_hi) ensures favorable net moves never inflate equity.
        close_t = ((xm + step_ms - 1) // step_ms) * step_ms
        ic = int((close_t - t_min) // step_ms)
        if 0 <= ic < n_grid:
            p = int(np.searchsorted(cm_s, close_t))
            if p < len(cm_s) and cm_s[p] == close_t:
                lo_eff = max(float(lo_s[p]), stop) if side == 1 else float(lo_s[p])
                hi_eff = float(hi_s[p]) if side == 1 else min(float(hi_s[p]), stop)
                adv_px = lo_eff if side == 1 else hi_eff
                xc = float(getattr(r, "exit_cost_u", ec))
                b_lo = max(-margin, notional * side * (lo_eff - entry) / entry - ec - xc - fu)
                b_hi = max(-margin, notional * side * (hi_eff - entry) / entry - ec - xc - fu)
                b_ad = max(-margin, notional * side * (adv_px - entry) / entry - ec - xc - fu)
                unreal_all_lo[ic] += (b_lo - pnl_u)
                unreal_all_hi[ic] += (b_hi - pnl_u)
                unreal_decoupled[ic] += min(0.0, b_ad - pnl_u)

    eq_c = np.maximum(0.0, realized + unreal_close)
    eq_lo = np.maximum(0.0, realized + unreal_all_lo)
    eq_hi = np.maximum(0.0, realized + unreal_all_hi)
    eq_comove = np.minimum(eq_c, np.minimum(eq_lo, eq_hi))
    eq_dec = np.minimum(eq_comove, np.maximum(0.0, realized + unreal_decoupled))

    peak_c = np.maximum(float(init_eq), np.maximum.accumulate(eq_c))
    peak_prev = np.maximum(float(init_eq), np.r_[float(init_eq), peak_c[:-1]])

    dd_c = (peak_c - eq_c) / np.maximum(peak_c, 1e-9) * 100.0
    dd_cm = np.maximum((peak_prev - eq_comove) / np.maximum(peak_prev, 1e-9) * 100.0, dd_c)
    dd_dc = np.maximum((peak_prev - eq_dec) / np.maximum(peak_prev, 1e-9) * 100.0, dd_cm)

    ci = int(np.argmax(dd_c))
    mi = int(np.argmax(dd_cm))
    di = int(np.argmax(dd_dc))
    out: dict[str, Any] = {
        "final_eq": round(float(realized[-1]), 2),
        "mtm_close_dd_pct": round(float(dd_c[ci]), 2),
        "mtm_comove_worst_dd_pct": round(float(dd_cm[mi]), 2),
        "mtm_decoupled_worst_dd_pct": round(float(dd_dc[di]), 2),
        "mtm_close_dt": pd.Timestamp(int(grid[ci]), unit="ms", tz="UTC").strftime("%Y-%m-%d %H:%M UTC"),
        "mtm_comove_dt": pd.Timestamp(int(grid[mi]), unit="ms", tz="UTC").strftime("%Y-%m-%d %H:%M UTC"),
        "mtm_decoupled_dt": pd.Timestamp(int(grid[di]), unit="ms", tz="UTC").strftime("%Y-%m-%d %H:%M UTC"),
    }
    if return_curve:
        out["curve"] = pd.DataFrame({
            "ts_ms": grid,
            "realized_eq": realized,
            "mtm_close_eq": eq_c,
            "mtm_comove_eq": eq_comove,
            "mtm_decoupled_eq": eq_dec,
            "dd_close_pct": dd_c,
            "dd_comove_pct": dd_cm,
            "dd_decoupled_pct": dd_dc,
        })
    return out


def _split_tight_windows(entries_df: pd.DataFrame, max_bars: int = 15000) -> list[tuple[int, int, pd.DataFrame]]:
    """Group trades into tight contiguous windows without fusing 6 years of sequential trades into 1 giant frame."""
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
        must_merge = lo < cur_hi
        can_batch = (lo <= cur_hi + 288) and (max(cur_hi, hi) - cur_lo <= max_bars)
        if must_merge or can_batch:
            cur_hi = max(cur_hi, hi)
            cur_rows.append(idx)
        else:
            groups.append((cur_lo, cur_hi, cur_rows))
            cur_lo, cur_hi, cur_rows = lo, hi, [idx]
    groups.append((cur_lo, cur_hi, cur_rows))
    return [(lo, hi, df.iloc[rows].copy()) for lo, hi, rows in groups]


def _worker_run_nautilus_legs(
    task: tuple[str, str, float, int, list[tuple[int, int, int, float]], str, list[str]],
) -> pd.DataFrame:
    """Execute deduplicated (event_ms, side, hold_h, sl_pct) specs for one symbol in NautilusTrader 1.231.0."""
    sym, pool, tick, dec, unique_specs, resolution, fund_months = task
    if not unique_specs:
        return pd.DataFrame()

    if resolution == "5m":
        z = np.load(SHARED / "data_5m" / f"{sym}.npz")
        step_ms, exec_min, bars_per_hour = lt.M5_MS, 5, 12
        policy = HORIZON_STOP_5M
    else:
        z = np.load(SHARED / "data_1h" / f"{sym}.npz")
        step_ms, exec_min, bars_per_hour = lt.H1_MS, 60, 1
        policy = HORIZON_STOP_1H

    keep = (z["ts"] + step_ms) <= OOS_END_MS
    ts = z["ts"][keep]
    if len(ts) < 4:
        return pd.DataFrame()
    o, h, l, c = lt.snap_ohlc_to_tick(z["open"][keep], z["high"][keep], z["low"][keep], z["close"][keep], tick, dec)
    cm = ts + step_ms
    brk = np.flatnonzero(np.diff(ts) != step_ms) + 1
    blk = np.zeros(len(ts), dtype=np.int64)
    blk[brk] = 1
    blk = np.cumsum(blk)
    idx_by_cm = {int(t): i for i, t in enumerate(cm)}

    entries_list: list[dict[str, Any]] = []
    for k, (ev_ms, side, hold_h, sl_pct) in enumerate(unique_specs):
        ei = idx_by_cm.get(int(ev_ms))
        if ei is None or ei + 1 >= len(ts) or blk[ei + 1] != blk[ei]:
            continue
        px = float(c[ei])
        if px <= 2.0 * tick:
            continue
        if side == 1:
            stop = lt.align_tick(px * (1.0 - sl_pct), tick, dec, "floor")
            risk = px - stop
        else:
            stop = lt.align_tick(px * (1.0 + sl_pct), tick, dec, "ceil")
            risk = stop - px
        if stop <= 0.0 or risk < tick * (1.0 - 1e-7):
            continue
        entries_list.append({
            "trade_id": f"p4_{resolution}_{sym}_{k:05d}",
            "event_ms": int(ev_ms),
            "side": int(side),
            "hold_h_cfg": int(hold_h),
            "sl_pct_cfg": float(sl_pct),
            "entry_i": int(ei),
            "block": int(blk[ei]),
            "entry": px,
            "stop": stop,
            "risk": risk,
            "end_i_req": int(ei) + int(hold_h) * bars_per_hour,
        })

    if not entries_list:
        return pd.DataFrame()

    edf = pd.DataFrame(entries_list)
    out_parts: list[pd.DataFrame] = []
    for blk_id, bg in edf.groupby("block"):
        blk_idx = np.flatnonzero(blk == blk_id)
        if len(blk_idx) < 2:
            continue
        blk_lo, blk_hi = int(blk_idx[0]), int(blk_idx[-1])
        bg = bg.copy()
        bg["end_i"] = np.minimum(blk_hi, bg["end_i_req"].to_numpy(np.int64))
        bg = bg[bg["entry_i"] < bg["end_i"]]
        if bg.empty:
            continue

        # Merge ONLY strictly overlapping intervals (lo < cur_hi) so sequential non-overlapping
        # weekly trades do not fuse into a single 600k-bar 5m frame; group adjacent small chunks
        # up to ~15,000 bars (~52 days of 5m) for fast, bit-for-bit identical HEDGING execution.
        windows = _split_tight_windows(bg, max_bars=15000)
        for w_lo, w_hi, w_df in windows:
            w_lo, w_hi = max(blk_lo, int(w_lo)), min(blk_hi, int(w_hi))
            if w_hi <= w_lo:
                continue
            sub_cm = cm[w_lo: w_hi + 1]
            frame = pd.DataFrame(
                {"open": o[w_lo: w_hi + 1], "high": h[w_lo: w_hi + 1], "low": l[w_lo: w_hi + 1], "close": c[w_lo: w_hi + 1]},
                index=pd.to_datetime(sub_cm, unit="ms", utc=True),
            )
            e_frame = pd.DataFrame({
                "trade_id": w_df["trade_id"].to_numpy(),
                "entry_i": w_df["entry_i"].to_numpy(np.int64) - w_lo,
                "side": w_df["side"].to_numpy(np.int64),
                "entry": w_df["entry"].to_numpy(float),
                "stop": w_df["stop"].to_numpy(float),
                "risk": w_df["risk"].to_numpy(float),
                "end_i": w_df["end_i"].to_numpy(np.int64) - w_lo,
            })
            res_rows, _, _ = run_native(
                frame, np.full(len(frame), np.nan, dtype=np.float64), np.zeros(len(frame), dtype=np.float64),
                e_frame, policy, tick=tick, symbol="TKN", execution_minutes=exec_min, entry_order_mode="market",
            )
            res_rows["entry_ms"] = sub_cm[res_rows["entry_i"].to_numpy(np.int64)].astype(np.int64)
            res_rows["exit_ms"] = sub_cm[res_rows["exit_i"].to_numpy(np.int64)].astype(np.int64)
            res_rows["hold_h"] = (res_rows["exit_ms"] - res_rows["entry_ms"]) / float(lt.H1_MS)
            res_rows = res_rows.merge(
                w_df[["trade_id", "event_ms", "hold_h_cfg", "sl_pct_cfg"]],
                on="trade_id", how="left",
            )
            out_parts.append(res_rows)

    if not out_parts:
        return pd.DataFrame()
    full = pd.concat(out_parts, ignore_index=True)
    full["symbol"] = sym
    full["pool"] = pool

    # Attach exact historical funding settlement per leg (side=+1 pays +rate; side=-1 pays -rate)
    f_path = SHARED / "funding_index" / f"{sym}.npz"
    if f_path.exists() and fund_months:
        zf = np.load(f_path)
        f_times, f_rates = zf["times"], zf["rates"]
        f_mset = set(fund_months)
    else:
        f_times = np.empty(0, dtype=np.int64)
        f_rates = np.empty(0, dtype=np.float64)
        f_mset = set()
    covs, fbps = [], []
    for r in full.itertuples(index=False):
        cov, cbp, _ = lt.compute_trade_real_funding_bp(
            int(r.entry_ms), int(r.exit_ms), int(r.side), f_times, f_rates, f_mset,
        )
        covs.append(cov)
        fbps.append(cbp)
    full["funding_covered"] = covs
    full["real_funding_cost_bp"] = fbps

    keep_cols = [
        "symbol", "pool", "event_ms", "side", "hold_h_cfg", "sl_pct_cfg",
        "entry_ms", "exit_ms", "hold_h", "entry", "stop", "exit_price", "reason",
        "net_r", "net_notional_bp", "funding_covered", "real_funding_cost_bp",
    ]
    return full[[col for col in keep_cols if col in full.columns]]


def week_cluster_bootstrap_series(
    times_ms: np.ndarray,
    vals: np.ndarray,
    *,
    n_boot: int = N_BOOT,
    seed: int = SEED,
) -> dict[str, float | int]:
    """ISO-week clustered bootstrap mean, 95% CI, and one-sided p (H0: mean <= 0)."""
    ok = np.isfinite(vals)
    if np.sum(ok) < 2:
        return {"n": int(np.sum(ok)), "n_weeks": 0, "mean": float("nan"), "ci95_lo": float("nan"), "ci95_hi": float("nan"), "p_one": float("nan")}
    t_ok = times_ms[ok]
    v_ok = vals[ok]
    dt = pd.to_datetime(t_ok, unit="ms", utc=True)
    iso = dt.isocalendar()
    wk = (iso["year"].astype(str) + "-W" + iso["week"].astype(str).str.zfill(2)).to_numpy(object)
    g = pd.DataFrame({"wk": wk, "v": v_ok}).groupby("wk")["v"]
    sums = g.sum().to_numpy(float)
    cnts = g.count().to_numpy(float)
    nw = len(sums)
    if nw < 2:
        return {"n": len(v_ok), "n_weeks": nw, "mean": round(float(np.mean(v_ok)), 4), "ci95_lo": float("nan"), "ci95_hi": float("nan"), "p_one": float("nan")}
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, nw, size=(n_boot, nw))
    bm = sums[idx].sum(axis=1) / np.maximum(cnts[idx].sum(axis=1), 1.0)
    lo, hi = np.percentile(bm, [2.5, 97.5])
    return {
        "n": len(v_ok),
        "n_weeks": nw,
        "mean": round(float(np.mean(v_ok)), 4),
        "ci95_lo": round(float(lo), 4),
        "ci95_hi": round(float(hi), 4),
        "p_one": round(float(np.mean(bm <= 0.0)), 4),
    }


def _apply_leg_cost_bp(
    df: pd.DataFrame,
    *,
    slip_bp: float = 0.0,
    fund_mode: str = "none",
    short_ext_8h_bp: float = 0.0,
    long_ext_8h_bp: float = 0.0,
) -> np.ndarray:
    """Return effective per-leg return in notional bp after slippage and funding mode."""
    base_bp = df["net_notional_bp"].to_numpy(float)
    # Market entry + market/stop/timeout exit -> 2x slip_bp per leg
    slip_drag = 2.0 * slip_bp
    if fund_mode == "none":
        f_drag = np.zeros(len(df), dtype=float)
    elif fund_mode == "real_covered_zero_fallback":
        rf = df["real_funding_cost_bp"].to_numpy(float)
        f_drag = np.where(np.isfinite(rf), rf, 0.0)
    elif fund_mode == "real_strict_nan":
        rf = df["real_funding_cost_bp"].to_numpy(float)
        cov = df["funding_covered"].to_numpy(bool)
        f_drag = np.where(cov & np.isfinite(rf), rf, np.nan)
    elif fund_mode == "extreme_short":
        n_8h = np.floor(np.maximum(0.0, df["hold_h"].to_numpy(float)) / 8.0)
        sides = df["side"].to_numpy(int)
        f_drag = np.where(sides == -1, n_8h * short_ext_8h_bp, n_8h * long_ext_8h_bp)
    else:
        raise ValueError(fund_mode)
    return base_bp - slip_drag - f_drag


def build_schedule_and_allocations(
    panel: dict[str, Any],
    manifest_df: pd.DataFrame,
    locked: dict[str, Any],
) -> dict[str, Any]:
    """Generate strictly causal episode schedules and symbol lists for Directions A & B."""
    cm = panel["cm_grid"]
    btc4 = panel["btc4"]
    btc_idx = panel["btc_idx"]
    symbols = panel["symbols"]
    is_main = panel["is_main632"]
    is_btc = panel["is_btc"]
    age_days = panel["age_days"]
    turn14 = panel["turn_14d"]
    delivery_ms = panel["delivery_ms"]
    active_end_ms = panel["active_end_ms"]
    curr_status = manifest_df["current_status"].tolist()
    is_trading_now = np.array([s == "TRADING" for s in curr_status], dtype=bool)

    rel_maps = {
        7: panel["ret_7d"] - panel["ret_7d"][:, btc_idx: btc_idx + 1],
        14: panel["ret_14d"] - panel["ret_14d"][:, btc_idx: btc_idx + 1],
        30: panel["ret_30d"] - panel["ret_30d"][:, btc_idx: btc_idx + 1],
    }

    reg4 = btc4["btc_regime_4h"].to_numpy(object)
    rng = np.random.default_rng(SEED)

    # --- Direction A: BTC bear/shock short weak alts (continuous cooldown across IS->OOS) ---
    da = locked["direction_a"]
    lb_a = int(da["lookback_d"])
    hold_a = int(da["hold_h"])
    k_a = int(da["k"])
    sl_a = float(da["sl_pct"])
    min_age_a = float(da["min_age_days"])
    n_rand_a = int(da["n_random_control_baskets"])
    scores_a = rel_maps[lb_a]
    gate_a = np.isin(reg4, da["btc_gate"])
    step_a = hold_a // 4

    dir_a_episodes: dict[str, list[dict[str, Any]]] = {
        "A1_BTC_BEAR_SHORT_WEAK": [],
        "A2_BTC_BEAR_SHORT_WEAK_HIGHLIQ": [],
    }
    study_a_idx = np.flatnonzero((cm >= IS_START_MS) & (cm <= OOS_END_MS - hold_a * brf.H1_MS))

    for arm_name, liq_mode in (
        ("A1_BTC_BEAR_SHORT_WEAK", "top60pct"),
        ("A2_BTC_BEAR_SHORT_WEAK_HIGHLIQ", "top100"),
    ):
        next_ok = 0
        for t in study_a_idx:
            if t < next_ok or (not gate_a[t]):
                continue
            base = is_main & (~is_btc) & (age_days[t] >= min_age_a) & np.isfinite(turn14[t]) & np.isfinite(scores_a[t])
            if np.sum(base) < 25:
                continue
            if liq_mode == "top60pct":
                q40 = float(np.percentile(turn14[t, base], 40.0))
                elig = base & (turn14[t] >= q40)
            else:
                b_idx = np.flatnonzero(base)
                order = b_idx[np.argsort(-turn14[t, b_idx])]
                top_set = order[: min(100, len(order))]
                elig = np.zeros(len(symbols), dtype=bool)
                elig[top_set] = True
            sel = brf.select_causal_ranked_baskets(scores_a[t], elig, symbols, k=k_a, min_eligible=25)
            if not sel["ok"]:
                continue
            elig_syms = sel["eligible"]
            rand_baskets = [
                sorted(rng.choice(elig_syms, size=k_a, replace=False).tolist())
                for _ in range(n_rand_a)
            ]
            t_ms = int(cm[t])
            dir_a_episodes[arm_name].append({
                "arm_id": arm_name,
                "event_ms": t_ms,
                "split": "IS" if t_ms < OOS_START_MS else "OOS",
                "btc_regime": str(reg4[t]),
                "hold_h": hold_a,
                "sl_pct": sl_a,
                "sig_shorts": sel["bot_k"],
                "rand_baskets": rand_baskets,
                "n_eligible": sel["n_eligible"],
            })
            next_ok = t + step_a

    # --- Direction B: Market-Neutral schedule across 4 sensitivity variants ---
    db = locked["direction_b"]
    lb_b = int(db["lookback_d"])
    reb_b = int(db["rebalance_h"])
    k_b = int(db["k"])
    sl_b = float(db["sl_pct"])
    min_age_b = float(db["min_age_days"])
    scores_b = rel_maps[lb_b]
    step_b = reb_b // 4
    study_b_idx = np.flatnonzero((cm >= IS_START_MS) & (cm <= OOS_END_MS - reb_b * brf.H1_MS))
    sched_b = study_b_idx[::step_b]

    dir_b_episodes: dict[str, list[dict[str, Any]]] = {v: [] for v in db["sensitivity_variants"]}

    for t in sched_b:
        t_ms = int(cm[t])
        sp = "IS" if t_ms < OOS_START_MS else "OOS"
        # Near-delisting mask for sensitivity audit (30d before confirmed delivery / non-trading end)
        near_delist = (
            ((delivery_ms > 0) & ((delivery_ms - t_ms) <= 30 * brf.D1_MS))
            | ((~is_trading_now) & ((active_end_ms - t_ms) <= 30 * brf.D1_MS))
        )

        # Variant 1: base_main632_5m (top 60% 14d turnover)
        base1 = is_main & (~is_btc) & (age_days[t] >= min_age_b) & np.isfinite(turn14[t]) & np.isfinite(scores_b[t])
        if np.sum(base1) >= 30:
            q40 = float(np.percentile(turn14[t, base1], 40.0))
            sel1 = brf.select_causal_ranked_baskets(scores_b[t], base1 & (turn14[t] >= q40), symbols, k=k_b, min_eligible=30)
            if sel1["ok"]:
                dir_b_episodes["base_main632_5m"].append({
                    "variant": "base_main632_5m", "event_ms": t_ms, "split": sp,
                    "hold_h": reb_b, "sl_pct": sl_b, "top_k": sel1["top_k"], "bot_k": sel1["bot_k"], "n_eligible": sel1["n_eligible"],
                })

        # Variant 2: ex_delist30d_top100_5m (exclude near-delisting & retain only Top 100 liquid alts)
        base2 = base1 & (~near_delist)
        if np.sum(base2) >= 25:
            b2_idx = np.flatnonzero(base2)
            ord2 = b2_idx[np.argsort(-turn14[t, b2_idx])]
            elig2 = np.zeros(len(symbols), dtype=bool)
            elig2[ord2[: min(100, len(ord2))]] = True
            sel2 = brf.select_causal_ranked_baskets(scores_b[t], elig2, symbols, k=k_b, min_eligible=25)
            if sel2["ok"]:
                dir_b_episodes["ex_delist30d_top100_5m"].append({
                    "variant": "ex_delist30d_top100_5m", "event_ms": t_ms, "split": sp,
                    "hold_h": reb_b, "sl_pct": sl_b, "top_k": sel2["top_k"], "bot_k": sel2["bot_k"], "n_eligible": sel2["n_eligible"],
                })

        # Variant 3: debias_main632_1h_novol (apples-to-apples no-volume filter on main632)
        base3 = is_main & (~is_btc) & (age_days[t] >= min_age_b) & np.isfinite(scores_b[t])
        sel3 = brf.select_causal_ranked_baskets(scores_b[t], base3, symbols, k=k_b, min_eligible=25)
        if sel3["ok"]:
            dir_b_episodes["debias_main632_1h_novol"].append({
                "variant": "debias_main632_1h_novol", "event_ms": t_ms, "split": sp,
                "hold_h": reb_b, "sl_pct": sl_b, "top_k": sel3["top_k"], "bot_k": sel3["bot_k"], "n_eligible": sel3["n_eligible"],
            })

        # Variant 4: debias_all680_1h_novol (full 680 incl. 29 delisted + 19 new2026)
        base4 = (~is_btc) & (age_days[t] >= min_age_b) & np.isfinite(scores_b[t])
        sel4 = brf.select_causal_ranked_baskets(scores_b[t], base4, symbols, k=k_b, min_eligible=25)
        if sel4["ok"]:
            dir_b_episodes["debias_all680_1h_novol"].append({
                "variant": "debias_all680_1h_novol", "event_ms": t_ms, "split": sp,
                "hold_h": reb_b, "sl_pct": sl_b, "top_k": sel4["top_k"], "bot_k": sel4["bot_k"], "n_eligible": sel4["n_eligible"],
            })

    return {"dir_a": dir_a_episodes, "dir_b": dir_b_episodes}


def run_all_nautilus_executions(
    schedules: dict[str, Any],
    manifest_df: pd.DataFrame,
    funding_cov: dict[str, list[str]],
    workers: int,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Collect deduplicated 5m & 1H execution requests and run NautilusTrader 1.231.0 once."""
    specs_5m: dict[str, set[tuple[int, int, int, float]]] = {}
    specs_1h: dict[str, set[tuple[int, int, int, float]]] = {}

    def _add(store: dict[str, set[tuple[int, int, int, float]]], sym: str, ev_ms: int, side: int, hh: int, sl: float) -> None:
        store.setdefault(sym, set()).add((int(ev_ms), int(side), int(hh), round(float(sl), 6)))

    # Direction A (5m)
    for eps in schedules["dir_a"].values():
        for ep in eps:
            ev_ms, hh, sl = int(ep["event_ms"]), int(ep["hold_h"]), float(ep["sl_pct"])
            for s in ep["sig_shorts"]:
                _add(specs_5m, s, ev_ms, -1, hh, sl)
            for rb in ep["rand_baskets"]:
                for s in rb:
                    _add(specs_5m, s, ev_ms, -1, hh, sl)
            # Also add BTC long leg for context (squeeze diagnostic)
            _add(specs_5m, "BTCUSDT", ev_ms, 1, hh, 0.25)

    # Direction B (5m for main variants; 1H for debias variants)
    for vname, eps in schedules["dir_b"].items():
        store = specs_5m if vname.endswith("_5m") else specs_1h
        for ep in eps:
            ev_ms, hh, sl = int(ep["event_ms"]), int(ep["hold_h"]), float(ep["sl_pct"])
            for s in ep["top_k"]:
                _add(store, s, ev_ms, 1, hh, sl)
            for s in ep["bot_k"]:
                _add(store, s, ev_ms, -1, hh, sl)
            _add(store, "BTCUSDT", ev_ms, 1, hh, sl)

    man_by_sym = manifest_df.set_index("symbol")

    def _exec_pool(specs_map: dict[str, set[tuple[int, int, int, float]]], res_str: str) -> pd.DataFrame:
        tasks = []
        for sym, sp_set in sorted(specs_map.items()):
            mr = man_by_sym.loc[sym]
            tasks.append((
                sym, str(mr["pool"]), float(mr["tick"]), int(mr["dec"]),
                sorted(sp_set), res_str, funding_cov.get(sym, []),
            ))
        parts: list[pd.DataFrame] = []
        t_s = time.time()
        with ProcessPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(_worker_run_nautilus_legs, t) for t in tasks]
            for done, fut in enumerate(as_completed(futs), start=1):
                dfp = fut.result()
                if not dfp.empty:
                    parts.append(dfp)
                if done % 150 == 0 or done == len(futs):
                    print(f"   Nautilus {res_str}: {done}/{len(futs)} symbols ({time.time() - t_s:.1f}s)", flush=True)
        return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()

    print(f"   Dispatching 5m NautilusTrader ({len(specs_5m)} symbols, {sum(len(v) for v in specs_5m.values())} unique legs)...", flush=True)
    fills_5m = _exec_pool(specs_5m, "5m")
    print(f"   Dispatching 1H NautilusTrader ({len(specs_1h)} symbols, {sum(len(v) for v in specs_1h.values())} unique legs)...", flush=True)
    fills_1h = _exec_pool(specs_1h, "1h")
    return fills_5m, fills_1h


def evaluate_direction_a(
    schedules_a: dict[str, list[dict[str, Any]]],
    fills_5m: pd.DataFrame,
    px1h_lookup: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]],
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, pd.DataFrame]]:
    """Aggregate Direction A episodes, random-alt matched controls, squeeze risk, and MTM DD."""
    # Fast dict lookup: (symbol, event_ms, side, hold_h, sl_pct) -> row dict
    key_map: dict[tuple[str, int, int, int, float], dict[str, Any]] = {}
    for r in fills_5m.to_dict("records"):
        k = (str(r["symbol"]), int(r["event_ms"]), int(r["side"]), int(r["hold_h_cfg"]), round(float(r["sl_pct_cfg"]), 6))
        key_map[k] = r

    ep_rows: list[dict[str, Any]] = []
    # Keep normalized 1.0x-notional legs for MTM audit & Direction C blending
    arm_legs_raw: dict[str, list[dict[str, Any]]] = {arm: [] for arm in schedules_a}

    for arm_id, eps in schedules_a.items():
        for ep in eps:
            ev_ms, hh, sl = int(ep["event_ms"]), int(ep["hold_h"]), round(float(ep["sl_pct"]), 6)
            sig_recs = [key_map[(s, ev_ms, -1, hh, sl)] for s in ep["sig_shorts"] if (s, ev_ms, -1, hh, sl) in key_map]
            if not sig_recs:
                continue
            sdf = pd.DataFrame(sig_recs)
            btc_rec = key_map.get(("BTCUSDT", ev_ms, 1, hh, 0.25))
            btc_fwd_pct = float(btc_rec["exit_price"] / btc_rec["entry"] - 1.0) * 100.0 if btc_rec else float("nan")

            # Compute signal basket metrics under 0/10/15bp slip, real funding, extreme short funding
            sig_0 = float(np.mean(_apply_leg_cost_bp(sdf, slip_bp=0.0))) / 100.0
            sig_10 = float(np.mean(_apply_leg_cost_bp(sdf, slip_bp=10.0))) / 100.0
            sig_15 = float(np.mean(_apply_leg_cost_bp(sdf, slip_bp=15.0))) / 100.0
            sig_rf_strict = _apply_leg_cost_bp(sdf, slip_bp=0.0, fund_mode="real_strict_nan")
            cov_frac = float(np.mean(np.isfinite(sig_rf_strict)))
            sig_rf_cov = float(np.nanmean(sig_rf_strict)) / 100.0 if np.any(np.isfinite(sig_rf_strict)) else float("nan")
            sig_ext3 = float(np.mean(_apply_leg_cost_bp(sdf, slip_bp=0.0, fund_mode="extreme_short", short_ext_8h_bp=3.0))) / 100.0
            sig_ext5 = float(np.mean(_apply_leg_cost_bp(sdf, slip_bp=0.0, fund_mode="extreme_short", short_ext_8h_bp=5.0))) / 100.0
            sl_hit_rate = float((sdf["reason"].to_numpy(int) == 1).mean() * 100.0)
            worst_leg_pct = float(np.min(sdf["net_notional_bp"].to_numpy(float))) / 100.0

            # 5 Random same-regime same-liquidity alt short baskets
            r0_list, r10_list, r_sl_list = [], [], []
            for rb in ep["rand_baskets"]:
                r_recs = [key_map[(s, ev_ms, -1, hh, sl)] for s in rb if (s, ev_ms, -1, hh, sl) in key_map]
                if not r_recs:
                    continue
                rdf = pd.DataFrame(r_recs)
                r0_list.append(float(np.mean(_apply_leg_cost_bp(rdf, slip_bp=0.0))) / 100.0)
                r10_list.append(float(np.mean(_apply_leg_cost_bp(rdf, slip_bp=10.0))) / 100.0)
                r_sl_list.append(float((rdf["reason"].to_numpy(int) == 1).mean() * 100.0))
            if not r0_list:
                continue

            ep_rows.append({
                "arm_id": arm_id,
                "event_ms": ev_ms,
                "split": ep["split"],
                "btc_regime": ep["btc_regime"],
                "n_sig_coins": len(sdf),
                "btc_fwd_pct": round(btc_fwd_pct, 3),
                "sig_ret_0slip_pct": round(sig_0, 4),
                "sig_ret_10slip_pct": round(sig_10, 4),
                "sig_ret_15slip_pct": round(sig_15, 4),
                "sig_ret_realfund_pct": round(sig_rf_cov, 4) if math.isfinite(sig_rf_cov) else float("nan"),
                "funding_cov_frac": round(cov_frac, 3),
                "sig_ret_extfund3_pct": round(sig_ext3, 4),
                "sig_ret_extfund5_pct": round(sig_ext5, 4),
                "rand_ret_0slip_pct": round(float(np.mean(r0_list)), 4),
                "rand_ret_10slip_pct": round(float(np.mean(r10_list)), 4),
                "excess_selection_0slip_pct": round(sig_0 - float(np.mean(r0_list)), 4),
                "sl_hit_pct": round(sl_hit_rate, 2),
                "rand_sl_hit_pct": round(float(np.mean(r_sl_list)), 2),
                "worst_leg_pct": round(worst_leg_pct, 3),
            })

            # Save per-leg records with weight = 1/len(sdf) for portfolio compounding & MTM
            w_leg = 1.0 / len(sdf)
            for rec in sig_recs:
                arm_legs_raw[arm_id].append({
                    **rec,
                    "split": ep["split"],
                    "leg_weight": w_leg,
                })

    ep_df = pd.DataFrame(ep_rows)
    sum_rows: list[dict[str, Any]] = []
    arm_legs_df_map: dict[str, pd.DataFrame] = {}

    for arm_id, g_arm in ep_df.groupby("arm_id"):
        legs_all = pd.DataFrame(arm_legs_raw[str(arm_id)])
        arm_legs_df_map[str(arm_id)] = legs_all

        for sp in ("IS", "OOS", "FULL"):
            sub = g_arm if sp == "FULL" else g_arm[g_arm["split"] == sp]
            if sub.empty:
                continue
            tm = sub["event_ms"].to_numpy(np.int64)
            s0 = sub["sig_ret_0slip_pct"].to_numpy(float)
            s10 = sub["sig_ret_10slip_pct"].to_numpy(float)
            s15 = sub["sig_ret_15slip_pct"].to_numpy(float)
            r0 = sub["rand_ret_0slip_pct"].to_numpy(float)
            ex = sub["excess_selection_0slip_pct"].to_numpy(float)
            rf_ok = sub[sub["funding_cov_frac"] >= 0.8]

            b_sig = week_cluster_bootstrap_series(tm, s0, n_boot=N_BOOT, seed=SEED)
            b_ex = week_cluster_bootstrap_series(tm, ex, n_boot=N_BOOT, seed=SEED + 1)

            # Squeeze risk metrics: episodes where BTC rallies >= +5% during hold
            sq = sub[sub["btc_fwd_pct"] >= 5.0]
            # Compound 1.0x and 0.5x notional portfolio + hourly MTM DD (0bp slip)
            sub_legs = legs_all if sp == "FULL" else legs_all[legs_all["split"] == sp]
            mtm_1x = _sim_basket_mtm(sub_legs, px1h_lookup, gross_x=1.0, slip_bp=0.0, step_ms=lt.H1_MS)
            mtm_05x = _sim_basket_mtm(sub_legs, px1h_lookup, gross_x=0.5, slip_bp=0.0, step_ms=lt.H1_MS)
            mtm_1x_10 = _sim_basket_mtm(sub_legs, px1h_lookup, gross_x=1.0, slip_bp=10.0, step_ms=lt.H1_MS)

            sum_rows.append({
                "arm_id": str(arm_id),
                "split": sp,
                "n_episodes": len(sub),
                "n_weeks": b_sig["n_weeks"],
                "win_pct": round(float((s0 > 0).mean() * 100.0), 2),
                "sig_mean_0slip_pct": round(float(np.mean(s0)), 3),
                "sig_wk_ci95_lo": b_sig["ci95_lo"],
                "sig_wk_ci95_hi": b_sig["ci95_hi"],
                "sig_wk_p_one": b_sig["p_one"],
                "sig_mean_10slip_pct": round(float(np.mean(s10)), 3),
                "sig_mean_15slip_pct": round(float(np.mean(s15)), 3),
                "rand_mean_0slip_pct": round(float(np.mean(r0)), 3),
                "selection_alpha_pct": round(float(np.mean(ex)), 3),
                "selection_wk_ci95_lo": b_ex["ci95_lo"],
                "selection_wk_ci95_hi": b_ex["ci95_hi"],
                "selection_wk_p_one": b_ex["p_one"],
                "realfund_cov_episodes": len(rf_ok),
                "sig_realfund_mean_pct": round(float(rf_ok["sig_ret_realfund_pct"].mean()), 3) if len(rf_ok) else float("nan"),
                "sig_extfund3_pct": round(float(sub["sig_ret_extfund3_pct"].mean()), 3),
                "sig_extfund5_pct": round(float(sub["sig_ret_extfund5_pct"].mean()), 3),
                "sl_hit_pct": round(float(sub["sl_hit_pct"].mean()), 2),
                "rand_sl_hit_pct": round(float(sub["rand_sl_hit_pct"].mean()), 2),
                "p05_episode_ret_pct": round(float(np.percentile(s0, 5.0)), 3),
                "worst_episode_ret_pct": round(float(np.min(s0)), 3),
                "btc_squeeze_n": len(sq),
                "btc_squeeze_mean_ret_pct": round(float(sq["sig_ret_0slip_pct"].mean()), 3) if len(sq) else float("nan"),
                "port_1x_final_u": mtm_1x["final_eq"],
                "port_1x_mtm_close_dd_pct": mtm_1x["mtm_close_dd_pct"],
                "port_1x_mtm_comove_dd_pct": mtm_1x["mtm_comove_worst_dd_pct"],
                "port_05x_final_u": mtm_05x["final_eq"],
                "port_05x_mtm_comove_dd_pct": mtm_05x["mtm_comove_worst_dd_pct"],
                "port_1x_10slip_final_u": mtm_1x_10["final_eq"],
                "port_1x_10slip_mtm_comove_dd_pct": mtm_1x_10["mtm_comove_worst_dd_pct"],
            })

    return ep_df, pd.DataFrame(sum_rows), arm_legs_df_map


def _sim_basket_mtm(
    legs_df: pd.DataFrame,
    px_lookup: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]],
    *,
    gross_x: float = 1.0,
    slip_bp: float = 0.0,
    fund_mode: str = "none",
    short_ext_8h_bp: float = 0.0,
    long_ext_8h_bp: float = 0.0,
    step_ms: int = lt.H1_MS,
    init_eq: float = 1000.0,
    leverage: float = 3.0,
    return_curve: bool = False,
) -> dict[str, Any]:
    """Compound sequential non-overlapping basket episodes and compute exact multi-leg MTM DD."""
    if legs_df.empty:
        return compute_hedge_mtm_dd(pd.DataFrame(), px_lookup, step_ms=step_ms, init_eq=init_eq, return_curve=return_curve)

    eq = float(init_eq)
    sized_rows: list[dict[str, Any]] = []
    for _ev_ms, grp in legs_df.groupby("event_ms", sort=True):
        if eq <= 1.0:
            break
        eff_bps = _apply_leg_cost_bp(
            grp,
            slip_bp=slip_bp,
            fund_mode=fund_mode,
            short_ext_8h_bp=short_ext_8h_bp,
            long_ext_8h_bp=long_ext_8h_bp,
        )
        ep_pnl = 0.0
        for rec, ebp in zip(grp.itertuples(index=False), eff_bps):
            w = float(rec.leg_weight)
            notional = eq * gross_x * w
            margin = notional / leverage
            ec_bp = TAKER_FEE * 10000.0 + slip_bp
            # Compute funding drag bp separately for MTM linear accrual
            base_after_slip = float(rec.net_notional_bp) - 2.0 * slip_bp
            fund_bp = base_after_slip - float(ebp) if math.isfinite(float(ebp)) else 0.0
            pnl_u = max(notional * (float(ebp) / 10000.0), -margin) if math.isfinite(float(ebp)) else 0.0
            ep_pnl += pnl_u
            sized_rows.append({
                "symbol": str(rec.symbol),
                "side": int(rec.side),
                "entry_ms": int(rec.entry_ms),
                "exit_ms": int(rec.exit_ms),
                "entry": float(rec.entry),
                "stop": float(rec.stop),
                "notional": notional,
                "margin": margin,
                "entry_cost_u": notional * ec_bp / 10000.0,
                "exit_cost_u": notional * ec_bp / 10000.0,
                "fund_u_total": notional * fund_bp / 10000.0,
                "pnl_u": pnl_u,
            })
        eq = max(0.0, eq + ep_pnl)

    sized_df = pd.DataFrame(sized_rows)
    return compute_hedge_mtm_dd(sized_df, px_lookup, step_ms=step_ms, init_eq=init_eq, return_curve=return_curve)


def evaluate_direction_b(
    schedules_b: dict[str, list[dict[str, Any]]],
    fills_5m: pd.DataFrame,
    fills_1h: pd.DataFrame,
    px1h_lookup: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]],
    px5m_lookup: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]],
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, pd.DataFrame], dict[str, pd.DataFrame]]:
    """Evaluate Direction B1 (Long Top-K + Short Bot-K) & B2 (Long BTC + Short Bot-K) across all 4 variants."""
    def _to_map(df: pd.DataFrame) -> dict[tuple[str, int, int, int, float], dict[str, Any]]:
        m: dict[tuple[str, int, int, int, float], dict[str, Any]] = {}
        for r in df.to_dict("records"):
            k = (str(r["symbol"]), int(r["event_ms"]), int(r["side"]), int(r["hold_h_cfg"]), round(float(r["sl_pct_cfg"]), 6))
            m[k] = r
        return m

    map_5m = _to_map(fills_5m)
    map_1h = _to_map(fills_1h)

    ep_rows: list[dict[str, Any]] = []
    legs_by_key: dict[tuple[str, str], list[dict[str, Any]]] = {}

    for variant, eps in schedules_b.items():
        kmap = map_5m if variant.endswith("_5m") else map_1h
        for arm_id, long_mode in (("B1_MN_LONG_TOPK_SHORT_BOTK", "TOPK"), ("B2_MN_LONG_BTC_SHORT_BOTK", "BTC")):
            legs_list: list[dict[str, Any]] = []
            for ep in eps:
                ev_ms, hh, sl = int(ep["event_ms"]), int(ep["hold_h"]), round(float(ep["sl_pct"]), 6)
                long_syms = ep["top_k"] if long_mode == "TOPK" else ["BTCUSDT"]
                short_syms = ep["bot_k"]

                l_recs = [kmap[(s, ev_ms, 1, hh, sl)] for s in long_syms if (s, ev_ms, 1, hh, sl) in kmap]
                s_recs = [kmap[(s, ev_ms, -1, hh, sl)] for s in short_syms if (s, ev_ms, -1, hh, sl) in kmap]
                if not l_recs or not s_recs:
                    continue
                ldf = pd.DataFrame(l_recs)
                sdf = pd.DataFrame(s_recs)

                # Dollar-neutral 1.0x gross = 0.5x Long + 0.5x Short (4-leg real OKX Lv1 fees included!)
                # For 2.0x gross (1.0x Long + 1.0x Short), returns & costs double linearly before leverage liquidation.
                def _mn_ret(
                    slip_bp: float,
                    fund_mode: str = "none",
                    s_ext: float = 0.0,
                    l_ext: float = 0.0,
                    _ldf: pd.DataFrame = ldf,
                    _sdf: pd.DataFrame = sdf,
                ) -> float:
                    lr = _apply_leg_cost_bp(_ldf, slip_bp=slip_bp, fund_mode=fund_mode, short_ext_8h_bp=s_ext, long_ext_8h_bp=l_ext)
                    sr = _apply_leg_cost_bp(_sdf, slip_bp=slip_bp, fund_mode=fund_mode, short_ext_8h_bp=s_ext, long_ext_8h_bp=l_ext)
                    if not (np.any(np.isfinite(lr)) and np.any(np.isfinite(sr))):
                        return float("nan")
                    return 0.5 * (float(np.nanmean(lr)) + float(np.nanmean(sr))) / 100.0

                r_0 = _mn_ret(0.0)
                r_10 = _mn_ret(10.0)
                r_15 = _mn_ret(15.0)
                l_cov = float(ldf["funding_covered"].mean())
                s_cov = float(sdf["funding_covered"].mean())
                both_cov = min(l_cov, s_cov)
                r_rf = _mn_ret(0.0, fund_mode="real_strict_nan") if both_cov >= 0.8 else float("nan")
                # Short-leg real covered funding + conservative 1bp/8h long-leg baseline (important for B2 where BTC funding is absent)
                if s_cov >= 0.8:
                    s_rf_leg = _apply_leg_cost_bp(sdf, slip_bp=0.0, fund_mode="real_strict_nan")
                    l_1bp_leg = _apply_leg_cost_bp(ldf, slip_bp=0.0, fund_mode="extreme_short", short_ext_8h_bp=0.0, long_ext_8h_bp=1.0)
                    r_short_rf_long1bp = 0.5 * (float(np.nanmean(l_1bp_leg)) + float(np.nanmean(s_rf_leg))) / 100.0
                    s_rf_cost_bp = float(np.nanmean(sdf.loc[sdf["funding_covered"], "real_funding_cost_bp"].to_numpy(float)))
                else:
                    r_short_rf_long1bp = float("nan")
                    s_rf_cost_bp = float("nan")
                r_ext3 = _mn_ret(0.0, fund_mode="extreme_short", s_ext=3.0, l_ext=1.0)
                r_ext5 = _mn_ret(0.0, fund_mode="extreme_short", s_ext=5.0, l_ext=1.0)

                l_ret0 = float(np.mean(ldf["net_notional_bp"].to_numpy(float))) / 100.0
                s_ret0 = float(np.mean(sdf["net_notional_bp"].to_numpy(float))) / 100.0
                sl_rate_l = float((ldf["reason"].to_numpy(int) == 1).mean() * 100.0)
                sl_rate_s = float((sdf["reason"].to_numpy(int) == 1).mean() * 100.0)

                ep_rows.append({
                    "variant": variant,
                    "arm_id": arm_id,
                    "event_ms": ev_ms,
                    "split": ep["split"],
                    "n_long": len(ldf),
                    "n_short": len(sdf),
                    "long_leg_0slip_pct": round(l_ret0, 4),
                    "short_leg_0slip_pct": round(s_ret0, 4),
                    "mn_1x_0slip_pct": round(r_0, 4),
                    "mn_1x_10slip_pct": round(r_10, 4),
                    "mn_1x_15slip_pct": round(r_15, 4),
                    "mn_1x_realfund_pct": round(r_rf, 4) if math.isfinite(r_rf) else float("nan"),
                    "funding_min_cov": round(both_cov, 3),
                    "short_fund_cov": round(s_cov, 3),
                    "short_leg_rf_cost_bp": round(s_rf_cost_bp, 2) if math.isfinite(s_rf_cost_bp) else float("nan"),
                    "mn_1x_short_rf_long1bp_pct": round(r_short_rf_long1bp, 4) if math.isfinite(r_short_rf_long1bp) else float("nan"),
                    "mn_1x_extfund3_pct": round(r_ext3, 4),
                    "mn_1x_extfund5_pct": round(r_ext5, 4),
                    "sl_rate_long_pct": round(sl_rate_l, 2),
                    "sl_rate_short_pct": round(sl_rate_s, 2),
                })

                # Record weighted legs (sum of weights = 0.5 long + 0.5 short = 1.0 gross)
                wl = 0.5 / len(ldf)
                ws = 0.5 / len(sdf)
                for rec in l_recs:
                    legs_list.append({**rec, "split": ep["split"], "leg_weight": wl})
                for rec in s_recs:
                    legs_list.append({**rec, "split": ep["split"], "leg_weight": ws})

            legs_by_key[(variant, arm_id)] = legs_list

    ep_df = pd.DataFrame(ep_rows)
    sum_rows: list[dict[str, Any]] = []
    base_legs_out: dict[str, pd.DataFrame] = {}
    base_curves_out: dict[str, pd.DataFrame] = {}

    for (variant, arm_id), g_va in ep_df.groupby(["variant", "arm_id"]):
        legs_df = pd.DataFrame(legs_by_key[(str(variant), str(arm_id))])
        if str(variant) == "base_main632_5m":
            base_legs_out[str(arm_id)] = legs_df

        for sp in ("IS", "OOS", "FULL"):
            sub = g_va if sp == "FULL" else g_va[g_va["split"] == sp]
            if sub.empty:
                continue
            tm = sub["event_ms"].to_numpy(np.int64)
            v0 = sub["mn_1x_0slip_pct"].to_numpy(float)
            v10 = sub["mn_1x_10slip_pct"].to_numpy(float)
            v15 = sub["mn_1x_15slip_pct"].to_numpy(float)
            rf_ok = sub[sub["mn_1x_realfund_pct"].notna()]

            b0 = week_cluster_bootstrap_series(tm, v0, n_boot=N_BOOT, seed=SEED)
            b10 = week_cluster_bootstrap_series(tm, v10, n_boot=N_BOOT, seed=SEED + 1)

            sub_legs = legs_df if sp == "FULL" else legs_df[legs_df["split"] == sp]
            # 1H MTM (all variants, 1.0x gross and 2.0x gross)
            mtm1h_1x = _sim_basket_mtm(
                sub_legs, px1h_lookup, gross_x=1.0, slip_bp=0.0, step_ms=lt.H1_MS,
                return_curve=(str(variant) == "base_main632_5m" and sp == "FULL"),
            )
            mtm1h_2x = _sim_basket_mtm(sub_legs, px1h_lookup, gross_x=2.0, slip_bp=0.0, step_ms=lt.H1_MS)
            mtm1h_1x_10 = _sim_basket_mtm(sub_legs, px1h_lookup, gross_x=1.0, slip_bp=10.0, step_ms=lt.H1_MS)
            mtm1h_1x_ext5 = _sim_basket_mtm(
                sub_legs, px1h_lookup, gross_x=1.0, slip_bp=0.0,
                fund_mode="extreme_short", short_ext_8h_bp=5.0, long_ext_8h_bp=1.0, step_ms=lt.H1_MS,
            )

            # Covered short-leg real funding distribution persisted cleanly per variant/arm/split
            s_rf_ok = sub[sub["mn_1x_short_rf_long1bp_pct"].notna()]
            short_legs_cov = sub_legs[(sub_legs["side"] == -1) & (sub_legs["funding_covered"])]
            s_rf_vals = short_legs_cov["real_funding_cost_bp"].to_numpy(float) if not short_legs_cov.empty else np.empty(0)
            s_rf_vals = s_rf_vals[np.isfinite(s_rf_vals)]

            if str(variant) == "base_main632_5m" and sp == "FULL" and "curve" in mtm1h_1x:
                base_curves_out[str(arm_id)] = mtm1h_1x["curve"]

            # Exact 5m MTM cross-check on base_main632_5m (IS & OOS)
            mtm5m_close = float("nan")
            mtm5m_comove = float("nan")
            if str(variant) == "base_main632_5m" and sp in ("IS", "OOS"):
                m5 = _sim_basket_mtm(sub_legs, px5m_lookup, gross_x=1.0, slip_bp=0.0, step_ms=lt.M5_MS)
                mtm5m_close = m5["mtm_close_dd_pct"]
                mtm5m_comove = m5["mtm_comove_worst_dd_pct"]

            # Annualized Sharpe (based on period cadence)
            periods_yr = 365.25 * 24.0 / max(1.0, float(locked_reb_h(sub_legs)))
            ann_sh0 = float(np.mean(v0) / max(np.std(v0, ddof=1), 1e-6) * math.sqrt(periods_yr)) if len(v0) > 2 else float("nan")

            sum_rows.append({
                "variant": str(variant),
                "arm_id": str(arm_id),
                "split": sp,
                "n_periods": len(sub),
                "n_weeks": b0["n_weeks"],
                "win_pct": round(float((v0 > 0).mean() * 100.0), 2),
                "ann_sharpe_0slip": round(ann_sh0, 2) if math.isfinite(ann_sh0) else float("nan"),
                "mn_1x_0slip_mean_pct": round(float(np.mean(v0)), 3),
                "mn_1x_0slip_wk_ci95_lo": b0["ci95_lo"],
                "mn_1x_0slip_wk_ci95_hi": b0["ci95_hi"],
                "mn_1x_0slip_wk_p_one": b0["p_one"],
                "mn_1x_10slip_mean_pct": round(float(np.mean(v10)), 3),
                "mn_1x_10slip_wk_p_one": b10["p_one"],
                "mn_1x_15slip_mean_pct": round(float(np.mean(v15)), 3),
                "realfund_cov_periods": len(rf_ok),
                "mn_1x_realfund_mean_pct": round(float(rf_ok["mn_1x_realfund_pct"].mean()), 3) if len(rf_ok) else float("nan"),
                "short_rf_cov_periods": len(s_rf_ok),
                "mn_1x_short_rf_long1bp_mean_pct": round(float(s_rf_ok["mn_1x_short_rf_long1bp_pct"].mean()), 3) if len(s_rf_ok) else float("nan"),
                "short_rf_n_legs": len(s_rf_vals),
                "short_rf_mean_cost_bp": round(float(np.mean(s_rf_vals)), 2) if len(s_rf_vals) else float("nan"),
                "short_rf_median_cost_bp": round(float(np.median(s_rf_vals)), 2) if len(s_rf_vals) else float("nan"),
                "short_rf_p95_cost_bp": round(float(np.percentile(s_rf_vals, 95.0)), 2) if len(s_rf_vals) else float("nan"),
                "short_rf_max_cost_bp": round(float(np.max(s_rf_vals)), 2) if len(s_rf_vals) else float("nan"),
                "mn_1x_extfund3_mean_pct": round(float(sub["mn_1x_extfund3_pct"].mean()), 3),
                "mn_1x_extfund5_mean_pct": round(float(sub["mn_1x_extfund5_pct"].mean()), 3),
                "long_leg_0slip_mean_pct": round(float(sub["long_leg_0slip_pct"].mean()), 3),
                "short_leg_0slip_mean_pct": round(float(sub["short_leg_0slip_pct"].mean()), 3),
                "sl_rate_long_pct": round(float(sub["sl_rate_long_pct"].mean()), 2),
                "sl_rate_short_pct": round(float(sub["sl_rate_short_pct"].mean()), 2),
                "port_1x_final_u": mtm1h_1x["final_eq"],
                "port_1x_mtm1h_close_dd_pct": mtm1h_1x["mtm_close_dd_pct"],
                "port_1x_mtm1h_comove_dd_pct": mtm1h_1x["mtm_comove_worst_dd_pct"],
                "port_1x_mtm1h_decoupled_dd_pct": mtm1h_1x["mtm_decoupled_worst_dd_pct"],
                "port_1x_mtm5m_close_dd_pct": mtm5m_close,
                "port_1x_mtm5m_comove_dd_pct": mtm5m_comove,
                "port_2x_final_u": mtm1h_2x["final_eq"],
                "port_2x_mtm1h_comove_dd_pct": mtm1h_2x["mtm_comove_worst_dd_pct"],
                "port_1x_10slip_final_u": mtm1h_1x_10["final_eq"],
                "port_1x_10slip_mtm1h_comove_dd_pct": mtm1h_1x_10["mtm_comove_worst_dd_pct"],
                "port_1x_ext5_final_u": mtm1h_1x_ext5["final_eq"],
                "port_1x_ext5_mtm1h_comove_dd_pct": mtm1h_1x_ext5["mtm_comove_worst_dd_pct"],
            })

    return ep_df, pd.DataFrame(sum_rows), base_legs_out, base_curves_out


def locked_reb_h(sub_legs: pd.DataFrame) -> float:
    if sub_legs.empty or "hold_h_cfg" not in sub_legs.columns:
        return 168.0
    return float(sub_legs["hold_h_cfg"].iloc[0])


def evaluate_direction_c_portfolios(
    locked: dict[str, Any],
    a1_legs: pd.DataFrame,
    b1_legs: pd.DataFrame,
    b2_legs: pd.DataFrame,
    px1h_lookup: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]],
) -> tuple[pd.DataFrame, dict[str, pd.DataFrame]]:
    """Run Direction C cross-Phase IS-locked combined portfolios under strict joint hourly MTM audit."""
    p1 = pd.read_parquet(P1_DIR / "results_632_5m.parquet")
    p1_l3 = p1[(p1["kind"] == "signal") & (p1["scenario"] == "L3_1h_break_btc_bull_long") & (p1["exit_arm"] == "L3_h1_cloud_240h")].copy()
    p1_s1 = p1[(p1["kind"] == "signal") & (p1["scenario"] == "S1_4h_break_reclaim_short") & (p1["exit_arm"] == "S1_tp5r_336h") & (p1["path_mode"] == "OHLC")].copy()

    # Attach Phase 3 NY open-day tag for C4 (IS-validated S1 weekday filter)
    cal_df = nyc.build_ny_calendar("2020-03-01", "2026-10-27")
    s1_ny = nyc.classify_timestamps_ny(p1_s1["confirm_close_ms"].to_numpy(np.int64), cal_df)
    p1_s1 = p1_s1.reset_index(drop=True)
    p1_s1["is_nyse_open"] = s1_ny["is_nyse_open"].astype("boolean").fillna(False).to_numpy(bool)

    rows: list[dict[str, Any]] = []
    curves_out: dict[str, pd.DataFrame] = {}

    for pcfg in locked["direction_c_portfolios"]:
        pid = str(pcfg["portfolio_id"])
        l3_rp = float(pcfg["l3_risk_pct"])
        s1_rp = float(pcfg["s1_risk_pct"])
        s1_filt = bool(pcfg["s1_apply_p3_filter"])
        a_gx = float(pcfg["dir_a_gross_x"])
        b1_gx = float(pcfg["dir_b1_gross_x"])
        b2_gx = float(pcfg["dir_b2_gross_x"])

        for slip_bp in (0.0, 10.0):
            for sp, t_lo, t_hi in (
                ("IS", IS_START_MS, OOS_START_MS),
                ("OOS", OOS_START_MS, OOS_END_MS),
                ("FULL", IS_START_MS, OOS_END_MS),
            ):
                # Component 1: Phase 1 L3 (+ optional S1) simulated with strict margin cap on its own equity ledger
                # For clean joint-account realism, size all active legs from a unified live equity tracker!
                p1_parts = []
                if l3_rp > 0.0:
                    p1_parts.append(p1_l3 if sp == "FULL" else p1_l3[p1_l3["split"] == sp])
                if s1_rp > 0.0:
                    s1_sub = p1_s1[p1_s1["is_nyse_open"]] if s1_filt else p1_s1
                    p1_parts.append(s1_sub if sp == "FULL" else s1_sub[s1_sub["split"] == sp])

                p1_df = pd.concat(p1_parts, ignore_index=True) if p1_parts else pd.DataFrame()
                if not p1_df.empty:
                    p1_df = lt.apply_friction_bp(p1_df, mkt_slip_bp=slip_bp)

                # Build unified event stream: P1 trades (individual slots) + Basket episodes (A1/B1/B2)
                # Size every component proportionally to current shared account cash equity!
                b_sources: list[tuple[str, pd.DataFrame, float]] = []
                if a_gx > 0.0 and not a1_legs.empty:
                    b_sources.append(("A1", a1_legs if sp == "FULL" else a1_legs[a1_legs["split"] == sp], a_gx))
                if b1_gx > 0.0 and not b1_legs.empty:
                    b_sources.append(("B1", b1_legs if sp == "FULL" else b1_legs[b1_legs["split"] == sp], b1_gx))
                if b2_gx > 0.0 and not b2_legs.empty:
                    b_sources.append(("B2", b2_legs if sp == "FULL" else b2_legs[b2_legs["split"] == sp], b2_gx))

                joint_legs, real_dd_pct, final_u, n_p1_taken, n_b_eps = _simulate_joint_account(
                    p1_df, b_sources,
                    l3_risk_pct=l3_rp, s1_risk_pct=s1_rp, slip_bp=slip_bp, init_eq=1000.0,
                )
                mtm = compute_hedge_mtm_dd(
                    joint_legs, px1h_lookup, step_ms=lt.H1_MS, init_eq=1000.0,
                    return_curve=(slip_bp == 0.0 and sp == "FULL"),
                )
                if slip_bp == 0.0 and sp == "FULL" and "curve" in mtm:
                    curves_out[pid] = mtm["curve"]

                years = max(0.25, (t_hi - t_lo) / (365.25 * 24 * lt.H1_MS))
                cagr = ((final_u / 1000.0) ** (1.0 / years) - 1.0) * 100.0 if final_u > 0 else -100.0
                calmar = cagr / max(mtm["mtm_comove_worst_dd_pct"], 0.1)

                rows.append({
                    "portfolio_id": pid,
                    "split": sp,
                    "slip_bp": slip_bp,
                    "n_p1_trades": n_p1_taken,
                    "n_basket_episodes": n_b_eps,
                    "final_u": round(final_u, 2),
                    "mult": round(final_u / 1000.0, 3),
                    "cagr_pct": round(cagr, 2),
                    "realized_dd_pct": round(real_dd_pct, 2),
                    "mtm_close_dd_pct": mtm["mtm_close_dd_pct"],
                    "mtm_comove_worst_dd_pct": mtm["mtm_comove_worst_dd_pct"],
                    "mtm_decoupled_worst_dd_pct": mtm["mtm_decoupled_worst_dd_pct"],
                    "calmar_comove": round(calmar, 2),
                    "under_35_redline": bool(mtm["mtm_comove_worst_dd_pct"] <= 35.0),
                    "mtm_comove_dt": mtm["mtm_comove_dt"],
                })

    return pd.DataFrame(rows), curves_out


def _simulate_joint_account(
    p1_df: pd.DataFrame,
    b_sources: list[tuple[str, pd.DataFrame, float]],
    *,
    l3_risk_pct: float,
    s1_risk_pct: float,
    slip_bp: float,
    init_eq: float = 1000.0,
    p1_slots: int = 6,
    leverage: float = 3.0,
) -> tuple[pd.DataFrame, float, float, int, int]:
    """Unified shared-equity simulator enforcing global ``sum(margin) <= equity`` across P1 + Basket legs."""
    events: list[tuple[int, int, str, Any]] = []
    if not p1_df.empty:
        p1_sorted = p1_df.sort_values(["entry_ms", "symbol", "scenario"]).reset_index(drop=True)
        for i, r in enumerate(p1_sorted.itertuples(index=False)):
            events.append((int(r.entry_ms), 0, "P1", (i, r)))
    for bname, bdf, gx in b_sources:
        if bdf.empty:
            continue
        for ev_ms, grp in bdf.groupby("event_ms", sort=True):
            events.append((int(ev_ms), 1, bname, (gx, grp)))
    events.sort(key=lambda x: (x[0], x[1]))

    cash_eq = float(init_eq)
    peak_eq = float(init_eq)
    max_dd = 0.0
    open_legs: list[dict[str, Any]] = []
    all_legs: list[dict[str, Any]] = []
    n_p1_taken = 0
    n_b_eps = 0

    def settle_until(ts_ms: int) -> None:
        nonlocal cash_eq, peak_eq, max_dd, open_legs
        closing = [p for p in open_legs if p["exit_ms"] <= ts_ms]
        closing.sort(key=lambda x: x["exit_ms"])
        for p in closing:
            cash_eq = max(0.0, cash_eq + p["pnl_u"])
            peak_eq = max(peak_eq, cash_eq)
            dd = (peak_eq - cash_eq) / peak_eq * 100.0 if peak_eq > 0 else 100.0
            max_dd = max(max_dd, dd)
        open_legs = [p for p in open_legs if p["exit_ms"] > ts_ms]

    for ev_ms, _prio, kind, payload in events:
        settle_until(ev_ms)
        if cash_eq <= 1.0:
            break
        used_margin = sum(p["margin"] for p in open_legs)

        if kind == "P1":
            _, r = payload
            p1_open = [p for p in open_legs if p["src"] == "P1"]
            if len(p1_open) >= p1_slots:
                continue
            if any(p["symbol"] == r.symbol for p in p1_open):
                continue
            side = int(r.side)
            rp = l3_risk_pct if side == 1 else s1_risk_pct
            if rp <= 0.0:
                continue
            risk_frac = float(r.risk) / float(r.entry)
            notional = min((cash_eq * rp) / max(risk_frac, 1e-4), cash_eq * 0.75)
            margin = notional / leverage
            if used_margin + margin > cash_eq + 1e-9:
                continue
            bp = float(r.eff_notional_bp)
            pnl_u = max(notional * (bp / 10000.0), -margin)
            ec_bp = float(r.entry_cost_bp)
            xc_bp = (MAKER_FEE * 10000.0) if int(r.reason) == 4 else (TAKER_FEE * 10000.0 + slip_bp)
            leg = {
                "src": "P1",
                "symbol": str(r.symbol),
                "side": side,
                "entry_ms": int(r.entry_ms),
                "exit_ms": int(r.exit_ms),
                "entry": float(r.entry),
                "stop": float(r.stop),
                "notional": notional,
                "margin": margin,
                "entry_cost_u": notional * ec_bp / 10000.0,
                "exit_cost_u": notional * xc_bp / 10000.0,
                "fund_u_total": 0.0,
                "pnl_u": pnl_u,
            }
            open_legs.append(leg)
            all_legs.append(leg)
            n_p1_taken += 1
        else:
            gx, grp = payload
            # Respect global strict margin cap: scale basket exposure down if needed
            req_margin = (cash_eq * gx) / leverage
            avail_margin = max(0.0, cash_eq - used_margin)
            scale = min(1.0, avail_margin / max(req_margin, 1e-9))
            if scale < 0.25:
                continue
            eff_bps = _apply_leg_cost_bp(grp, slip_bp=slip_bp, fund_mode="none")
            for rec, ebp in zip(grp.itertuples(index=False), eff_bps):
                notional = cash_eq * gx * scale * float(rec.leg_weight)
                margin = notional / leverage
                pnl_u = max(notional * (float(ebp) / 10000.0), -margin)
                ec_bp = TAKER_FEE * 10000.0 + slip_bp
                leg = {
                    "src": kind,
                    "symbol": str(rec.symbol),
                    "side": int(rec.side),
                    "entry_ms": int(rec.entry_ms),
                    "exit_ms": int(rec.exit_ms),
                    "entry": float(rec.entry),
                    "stop": float(rec.stop),
                    "notional": notional,
                    "margin": margin,
                    "entry_cost_u": notional * ec_bp / 10000.0,
                    "exit_cost_u": notional * ec_bp / 10000.0,
                    "fund_u_total": 0.0,
                    "pnl_u": pnl_u,
                }
                open_legs.append(leg)
                all_legs.append(leg)
            n_b_eps += 1

    settle_until(10**18)
    return pd.DataFrame(all_legs), max_dd, cash_eq, n_p1_taken, n_b_eps


def main() -> int:
    t0 = time.time()
    workers = min(8, os.cpu_count() or 4)
    print(f"=== Phase 4B: Single-Shot NautilusTrader 1.231.0 Sealed OOS Eval (workers={workers}) ===", flush=True)

    locked = json.loads((HERE / "locked_rules.json").read_text())
    btc4_df = pd.read_parquet(HERE / "btc_causal_regimes_4h_1d.parquet")
    manifest = pd.read_csv(SHARED / "universe_manifest.csv").sort_values(["pool", "symbol"]).reset_index(drop=True)
    funding_cov = json.loads((SHARED / "funding_coverage.json").read_text())

    print("1. Reconstructing causal 4H panel & generating locked schedules (A & B)...", flush=True)
    panel = p4a.build_4h_panel_matrices(manifest, btc4_df)
    schedules = build_schedule_and_allocations(panel, manifest, locked)
    for k, v in schedules["dir_a"].items():
        print(f"   Direction A [{k}]: {len(v)} episodes (IS={sum(e['split']=='IS' for e in v)}, OOS={sum(e['split']=='OOS' for e in v)})", flush=True)
    for k, v in schedules["dir_b"].items():
        print(f"   Direction B [{k}]: {len(v)} periods (IS={sum(e['split']=='IS' for e in v)}, OOS={sum(e['split']=='OOS' for e in v)})", flush=True)

    print("2. Executing ALL unique legs in NautilusTrader 1.231.0 (5m & 1H)...", flush=True)
    fills_5m, fills_1h = run_all_nautilus_executions(schedules, manifest, funding_cov, workers=workers)
    fills_5m.to_parquet(HERE / "nautilus_fills_5m_phase4.parquet", index=False)
    fills_1h.to_parquet(HERE / "nautilus_fills_1h_phase4.parquet", index=False)
    print(f"   Nautilus executions complete: 5m={len(fills_5m)}, 1H={len(fills_1h)} ({time.time() - t0:.1f}s)", flush=True)

    # Preload 1H & 5m price lookup for all traded symbols (needed for strict multi-leg MTM DD)
    print("3. Preloading 1H/5m price series for strict multi-leg MTM drawdown audit...", flush=True)
    p1_syms = set(pd.read_parquet(P1_DIR / "results_632_5m.parquet", columns=["symbol"])["symbol"].unique().tolist())
    all_1h_syms = sorted(set(fills_5m["symbol"].unique().tolist()) | set(fills_1h["symbol"].unique().tolist()) | p1_syms)
    px1h_lookup: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {}
    for sym in all_1h_syms:
        z1 = np.load(SHARED / "data_1h" / f"{sym}.npz")
        px1h_lookup[sym] = (z1["ts"] + lt.H1_MS, z1["low"], z1["high"], z1["close"])

    base5_syms = sorted({
        s for ep in schedules["dir_b"]["base_main632_5m"] for s in (ep["top_k"] + ep["bot_k"])
    } | {"BTCUSDT"})
    px5m_lookup: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {}
    for sym in base5_syms:
        z5 = np.load(SHARED / "data_5m" / f"{sym}.npz")
        px5m_lookup[sym] = (z5["ts"] + lt.M5_MS, z5["low"], z5["high"], z5["close"])

    print("4. Evaluating Direction A (BTC-bear short weak alts vs random-alt controls)...", flush=True)
    da_ep_df, da_sum_df, da_legs_map = evaluate_direction_a(schedules["dir_a"], fills_5m, px1h_lookup)
    da_ep_df.to_csv(HERE / "dir_a_episodes.csv", index=False)
    da_sum_df.to_csv(HERE / "dir_a_summary.csv", index=False)

    print("5. Evaluating Direction B (Market-neutral 4-leg costs, real/extreme funding, 1H/5m MTM, delist & 680 debias)...", flush=True)
    db_ep_df, db_sum_df, db_base_legs, db_curves = evaluate_direction_b(
        schedules["dir_b"], fills_5m, fills_1h, px1h_lookup, px5m_lookup,
    )
    db_ep_df.to_csv(HERE / "dir_b_periods.csv", index=False)
    db_sum_df.to_csv(HERE / "dir_b_summary.csv", index=False)
    curve_dir = HERE / "curves"
    curve_dir.mkdir(exist_ok=True)
    for k, cdf in db_curves.items():
        cdf.to_parquet(curve_dir / f"{k}_base_1x.parquet", index=False)

    print("6. Evaluating Direction C (Cross-Phase IS-locked portfolios vs 35% MTM DD red line)...", flush=True)
    dc_sum_df, dc_curves = evaluate_direction_c_portfolios(
        locked,
        da_legs_map["A1_BTC_BEAR_SHORT_WEAK"],
        db_base_legs["B1_MN_LONG_TOPK_SHORT_BOTK"],
        db_base_legs["B2_MN_LONG_BTC_SHORT_BOTK"],
        px1h_lookup,
    )
    dc_sum_df.to_csv(HERE / "dir_c_portfolio_ablation.csv", index=False)
    for pid, cdf in dc_curves.items():
        cdf.to_parquet(curve_dir / f"{pid}.parquet", index=False)

    summary = {
        "experiment_id": CFG["experiment_id"],
        "elapsed_sec": round(time.time() - t0, 2),
        "nautilus_executions_5m": len(fills_5m),
        "nautilus_executions_1h": len(fills_1h),
        "locked_rules": locked,
        "direction_a_summary": da_sum_df.to_dict("records"),
        "direction_b_summary": db_sum_df.to_dict("records"),
        "direction_c_summary": dc_sum_df.to_dict("records"),
    }
    (HERE / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))

    print(f"\n=== Phase 4B Complete in {time.time() - t0:.1f}s! ===", flush=True)
    print("\n--- Direction A Headline (IS vs Sealed OOS) ---")
    acols = ["arm_id", "split", "n_episodes", "sig_mean_0slip_pct", "sig_wk_p_one", "rand_mean_0slip_pct", "selection_alpha_pct", "selection_wk_p_one", "sl_hit_pct", "port_1x_final_u", "port_1x_mtm_comove_dd_pct"]
    print(da_sum_df[da_sum_df["split"].isin(["IS", "OOS"])][acols].to_string(index=False))

    print("\n--- Direction B Headline (IS vs Sealed OOS) ---")
    bcols = ["variant", "arm_id", "split", "n_periods", "mn_1x_0slip_mean_pct", "mn_1x_0slip_wk_p_one", "mn_1x_10slip_mean_pct", "mn_1x_realfund_mean_pct", "mn_1x_extfund5_mean_pct", "port_1x_final_u", "port_1x_mtm1h_comove_dd_pct", "port_1x_mtm5m_comove_dd_pct"]
    print(db_sum_df[db_sum_df["split"].isin(["IS", "OOS"])][bcols].to_string(index=False))

    print("\n--- Direction C Cross-Phase Portfolio Ablation (0bp slip, IS vs Sealed OOS) ---")
    ccols = ["portfolio_id", "split", "final_u", "cagr_pct", "realized_dd_pct", "mtm_close_dd_pct", "mtm_comove_worst_dd_pct", "mtm_decoupled_worst_dd_pct", "under_35_redline"]
    print(dc_sum_df[(dc_sum_df["slip_bp"] == 0.0) & (dc_sum_df["split"].isin(["IS", "OOS"]))][ccols].to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
