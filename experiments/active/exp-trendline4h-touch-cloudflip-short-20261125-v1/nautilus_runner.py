"""Shared NautilusTrader 1.231.0 5m runner & paired day/week cluster inference for touch->cloudflip shorts.

Used verbatim by BOTH Step 2 (IS-only) and Step 3 (Virgin Sealed OOS) so execution semantics
cannot drift by a single tick between IS and OOS.
"""
from __future__ import annotations

import os
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SHARED = ROOT / "experiments/active/exp-trendline4h-fullmarket-20261124-shared"
sys.path.insert(0, str(SHARED))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import lib_trendline as lt
from step1_extract_events import (
    H1_MS,
    M5_MS,
    M15_MS,
    aggregate_contiguous_tf,
    compute_segmented_ema20_50,
)

from yoyo.layers.l3_backtest.nautilus_independent import ExitPolicy, run_native

MAKER_FEE = 0.0002
TAKER_FEE = 0.0005
MAX_HOLD_H = 168


def make_exit_policy(arm: str, intrabar_path: str = "OHLC") -> ExitPolicy:
    if arm == "E1_cloud_flip_exit":
        return ExitPolicy(
            trail_arm_r=1e6,
            trail_atr_multiple=4.0,
            opposite_hour_exit=True,
            hour_exit_from_entry=True,
            round_trip_cost=0.0,
            fill_maker_fee=MAKER_FEE,
            fill_taker_fee=TAKER_FEE,
        )
    tp_map = {"E2_fixed_tp3r": 3.0, "E3_fixed_tp4r": 4.0, "E4_fixed_tp5r": 5.0}
    if arm in tp_map:
        return ExitPolicy(
            trail_arm_r=1e6,
            trail_atr_multiple=4.0,
            opposite_hour_exit=False,
            fixed_target_r=tp_map[arm],
            intrabar_path=intrabar_path,
            round_trip_cost=0.0,
            fill_maker_fee=MAKER_FEE,
            fill_taker_fee=TAKER_FEE,
        )
    raise ValueError(f"Unknown exit arm: {arm}")


def _build_5m_cloud_dir(
    cm5: np.ndarray,
    ts5: np.ndarray,
    o5: np.ndarray,
    h5: np.ndarray,
    l5: np.ndarray,
    c5: np.ndarray,
    v5: np.ndarray,
    tf_name: str,
) -> np.ndarray:
    """Global segmented EMA20/50 cloud direction projected strictly onto completed 15m/1H 5m closes."""
    tf_ms = M15_MS if tf_name == "15m" else H1_MS
    ts_tf, _o, _h, _l, c_tf, _v = aggregate_contiguous_tf(ts5, o5, h5, l5, c5, v5, tf_ms)
    e20, e50, _blk = compute_segmented_ema20_50(ts_tf, c_tf, tf_ms)
    cm_tf = ts_tf + tf_ms
    dir_tf = np.where(np.isfinite(e20) & np.isfinite(e50), np.where(e20 > e50, 1.0, -1.0), 0.0)

    hour_arr = np.zeros(len(cm5), dtype=np.float64)
    idx_map = {int(t): i for i, t in enumerate(cm5)}
    for t_c, d_val in zip(cm_tf, dir_tf):
        if d_val != 0.0:
            i5 = idx_map.get(int(t_c))
            if i5 is not None:
                hour_arr[i5] = d_val
    return hour_arr


def _worker_symbol(
    task: tuple[str, float, int, pd.DataFrame, list[tuple[str, str]], int],
) -> list[pd.DataFrame]:
    sym, tick, dec, entries_sym, arm_paths, hard_end_ms = task
    if entries_sym.empty:
        return []

    z5 = np.load(SHARED / "data_5m" / f"{sym}.npz")
    keep = (z5["ts"] + M5_MS) <= hard_end_ms
    ts5 = z5["ts"][keep].astype(np.int64)
    if len(ts5) < 10:
        return []
    o5, h5, l5, c5 = lt.snap_ohlc_to_tick(
        z5["open"][keep], z5["high"][keep], z5["low"][keep], z5["close"][keep], tick, dec,
    )
    v5 = z5["volume"][keep].astype(np.float64)
    cm5 = ts5 + M5_MS

    brk = np.flatnonzero(np.diff(ts5) != M5_MS) + 1
    blk5 = np.zeros(len(ts5), dtype=np.int64)
    blk5[brk] = 1
    blk5 = np.cumsum(blk5)
    idx5_by_cm = {int(t): i for i, t in enumerate(cm5)}

    # Precompute global 15m and 1H cloud direction arrays only for TFs present in entries_sym
    tfs_needed = set(entries_sym["tf"].unique())
    cloud_dirs: dict[str, np.ndarray] = {}
    need_cloud = any(arm == "E1_cloud_flip_exit" for arm, _ in arm_paths)
    if need_cloud:
        for tf_name in tfs_needed:
            cloud_dirs[tf_name] = _build_5m_cloud_dir(cm5, ts5, o5, h5, l5, c5, v5, tf_name)

    results_parts: list[pd.DataFrame] = []

    for tf_name, tf_grp in entries_sym.groupby("tf"):
        rows_prep: list[dict[str, Any]] = []
        for r in tf_grp.itertuples(index=False):
            ei = idx5_by_cm.get(int(r.entry_ms))
            if ei is None or ei + 1 >= len(ts5) or blk5[ei + 1] != blk5[ei]:
                continue
            ep = float(c5[ei])
            sp = float(r.stop_px)
            rk = sp - ep
            if ep <= 2.0 * tick or rk < tick * (1.0 - 1e-7):
                continue
            rows_prep.append({
                "trade_id": str(r.trade_id),
                "matched_signal_id": str(r.matched_signal_id),
                "kind": str(r.kind),
                "tf": str(tf_name),
                "split": str(r.split),
                "entry_ms": int(r.entry_ms),
                "entry_i": int(ei),
                "block": int(blk5[ei]),
                "side": -1,
                "entry": ep,
                "stop": sp,
                "risk": rk,
                "end_i_req": int(ei) + MAX_HOLD_H * 12,
            })
        if not rows_prep:
            continue
        edf = pd.DataFrame(rows_prep)
        h_global = cloud_dirs.get(str(tf_name), np.zeros(len(cm5), dtype=np.float64))

        for blk_id, bg in edf.groupby("block"):
            blk_idx = np.flatnonzero(blk5 == blk_id)
            if len(blk_idx) < 2:
                continue
            blk_lo, blk_hi = int(blk_idx[0]), int(blk_idx[-1])
            bg = bg.copy()
            bg["end_i"] = np.minimum(blk_hi, bg["end_i_req"].to_numpy(np.int64))
            bg = bg[bg["entry_i"] < bg["end_i"]]
            if bg.empty:
                continue
            windows = lt.merge_trade_windows(bg)

            for w_lo, w_hi, w_df in windows:
                w_lo, w_hi = max(blk_lo, int(w_lo)), min(blk_hi, int(w_hi))
                if w_hi <= w_lo:
                    continue
                sub_cm = cm5[w_lo: w_hi + 1]
                frame = pd.DataFrame(
                    {"open": o5[w_lo: w_hi + 1], "high": h5[w_lo: w_hi + 1], "low": l5[w_lo: w_hi + 1], "close": c5[w_lo: w_hi + 1]},
                    index=pd.to_datetime(sub_cm, unit="ms", utc=True),
                )
                atr_nan = np.full(len(frame), np.nan, dtype=np.float64)
                h_sub = h_global[w_lo: w_hi + 1]
                e_frame = pd.DataFrame({
                    "trade_id": w_df["trade_id"].to_numpy(),
                    "entry_i": w_df["entry_i"].to_numpy(np.int64) - w_lo,
                    "side": w_df["side"].to_numpy(np.int64),
                    "entry": w_df["entry"].to_numpy(float),
                    "stop": w_df["stop"].to_numpy(float),
                    "risk": w_df["risk"].to_numpy(float),
                    "end_i": w_df["end_i"].to_numpy(np.int64) - w_lo,
                })

                for arm, path_mode in arm_paths:
                    pol = make_exit_policy(arm, path_mode)
                    h_in = h_sub if arm == "E1_cloud_flip_exit" else np.zeros(len(frame), dtype=np.float64)
                    res, _, _ = run_native(
                        frame, atr_nan, h_in, e_frame, pol,
                        tick=tick, symbol="TKN", execution_minutes=5, entry_order_mode="market",
                    )
                    res["entry_i_global"] = res["entry_i"].to_numpy(np.int64) + w_lo
                    res["exit_i_global"] = res["exit_i"].to_numpy(np.int64) + w_lo
                    res["entry_ms"] = sub_cm[res["entry_i"].to_numpy(np.int64)].astype(np.int64)
                    res["exit_ms"] = sub_cm[res["exit_i"].to_numpy(np.int64)].astype(np.int64)
                    res["hold_h"] = (res["exit_ms"] - res["entry_ms"]) / float(H1_MS)
                    res["arm"] = arm
                    res["path_mode"] = "NA_NO_TP" if arm == "E1_cloud_flip_exit" else path_mode
                    res["symbol"] = sym
                    res = res.merge(
                        w_df[["trade_id", "matched_signal_id", "kind", "tf", "split"]],
                        on="trade_id", how="left",
                    )

                    # Exact net R at 0 / 10 / 15 bp slippage (Maker TP exit has 0 slippage; market/stop taker has 1 side slip)
                    ep_arr = res["entry"].to_numpy(float)
                    xp_arr = res["exit_price"].to_numpy(float)
                    rk_arr = res["risk"].to_numpy(float)
                    reason_arr = res["reason"].to_numpy(int)
                    is_maker_exit = (reason_arr == 2)  # native limit TP fill
                    exit_fee_rate = np.where(is_maker_exit, MAKER_FEE, TAKER_FEE)
                    gross_r = (ep_arr - xp_arr) / rk_arr
                    fee_r = (TAKER_FEE * ep_arr + exit_fee_rate * xp_arr) / rk_arr
                    res["gross_r"] = gross_r
                    res["net_r_0slip"] = gross_r - fee_r
                    res["net_pct_0slip"] = ((ep_arr - xp_arr) / ep_arr - TAKER_FEE - exit_fee_rate * (xp_arr / ep_arr)) * 100.0
                    # Slippage applies to taker entry (always) + taker exit (non-maker)
                    taker_sides = np.where(is_maker_exit, 1.0, 2.0)
                    slip_r_per_10bp = (0.0010 * ep_arr + np.where(is_maker_exit, 0.0, 0.0010 * xp_arr)) / rk_arr
                    res["net_r_10slip"] = res["net_r_0slip"] - slip_r_per_10bp
                    res["net_r_15slip"] = res["net_r_0slip"] - 1.5 * slip_r_per_10bp
                    res["taker_sides"] = taker_sides
                    results_parts.append(res)

    return results_parts


def run_nautilus_batch(
    entries_df: pd.DataFrame,
    arm_paths: list[tuple[str, str]],
    hard_end_ms: int,
    max_workers: int = 8,
) -> pd.DataFrame:
    man = pd.read_csv(SHARED / "universe_manifest.csv").set_index("symbol")
    tasks: list[tuple[str, float, int, pd.DataFrame, list[tuple[str, str]], int]] = []
    for sym, grp in entries_df.groupby("symbol"):
        if sym not in man.index:
            continue
        tick = float(man.loc[sym, "tick"])
        dec = int(man.loc[sym, "dec"])
        tasks.append((str(sym), tick, dec, grp.copy(), arm_paths, int(hard_end_ms)))

    all_parts: list[pd.DataFrame] = []
    n_w = min(max_workers, os.cpu_count() or 4)
    with ProcessPoolExecutor(max_workers=n_w) as ex:
        futs = [ex.submit(_worker_symbol, t) for t in tasks]
        for fut in as_completed(futs):
            all_parts.extend(fut.result())

    if not all_parts:
        return pd.DataFrame()
    return pd.concat(all_parts, ignore_index=True)


def summarize_paired_stats(
    sig_df: pd.DataFrame,
    ctrl_df: pd.DataFrame,
    r_col: str = "net_r_0slip",
    seed: int = 20261125,
    n_boot: int = 2000,
) -> dict[str, Any]:
    """Compute trade metrics + paired day-cluster & week-cluster bootstrap excess vs matched controls."""
    n_sig = len(sig_df)
    if n_sig == 0:
        return {"n_sig": 0}

    r_s = sig_df[r_col].to_numpy(float)
    wins = r_s[r_s > 0]
    losses = -r_s[r_s < 0]
    win_pct = float((r_s > 0).mean() * 100.0)
    avg_win = float(wins.mean()) if len(wins) else 0.0
    avg_loss = float(losses.mean()) if len(losses) else 0.0
    payoff = float(avg_win / avg_loss) if avg_loss > 0 else (99.0 if avg_win > 0 else 0.0)
    pf = float(wins.sum() / losses.sum()) if losses.sum() > 0 else (99.0 if wins.sum() > 0 else 0.0)

    # Match control mean per matched_signal_id
    c_grp = ctrl_df.groupby("matched_signal_id")[r_col].mean() if not ctrl_df.empty else pd.Series(dtype=float)
    paired = sig_df[["matched_signal_id", "entry_ms", r_col]].copy()
    paired["ctrl_r"] = paired["matched_signal_id"].map(c_grp)
    paired = paired.dropna(subset=["ctrl_r"])

    if len(paired) >= 5:
        paired["diff"] = paired[r_col] - paired["ctrl_r"]
        dt = pd.to_datetime(paired["entry_ms"], unit="ms", utc=True)
        paired["day"] = dt.dt.strftime("%Y-%m-%d")
        paired["week"] = dt.dt.strftime("%G-W%V")

        def _cluster_boot(col_grp: str) -> tuple[float, float, float, float]:
            g = paired.groupby(col_grp)["diff"].agg(["sum", "count"])
            sums = g["sum"].to_numpy(float)
            cnts = g["count"].to_numpy(float)
            eq_mean = float((sums / cnts).mean())
            m = len(sums)
            rng = np.random.default_rng(seed)
            idx = rng.integers(0, m, size=(n_boot, m))
            boot_vals = sums[idx].sum(axis=1) / cnts[idx].sum(axis=1)
            lo, hi = np.percentile(boot_vals, [2.5, 97.5])
            p_one = float(np.mean(boot_vals <= 0.0))
            return round(eq_mean, 4), round(float(lo), 4), round(float(hi), 4), round(p_one, 4)

        day_eq, d_lo, d_hi, d_p = _cluster_boot("day")
        _wk_eq, w_lo, w_hi, w_p = _cluster_boot("week")
        ex_r = round(float(paired["diff"].mean()), 4)
        ctrl_mean_r = round(float(paired["ctrl_r"].mean()), 4)
        n_days = int(paired["day"].nunique())
        n_weeks = int(paired["week"].nunique())
    else:
        ex_r = ctrl_mean_r = day_eq = d_lo = d_hi = d_p = w_lo = w_hi = w_p = float("nan")
        n_days = n_weeks = 0

    return {
        "n_sig": int(n_sig),
        "n_days": n_days,
        "n_weeks": n_weeks,
        "win_pct": round(win_pct, 2),
        "avg_win_r": round(avg_win, 3),
        "avg_loss_r": round(avg_loss, 3),
        "payoff_r": round(payoff, 3),
        "pf": round(pf, 3),
        "mean_r": round(float(r_s.mean()), 4),
        "median_r": round(float(np.median(r_s)), 4),
        "sum_r": round(float(r_s.sum()), 2),
        "mean_pct": round(float(sig_df["net_pct_0slip"].mean()), 2),
        "ctrl_mean_r": ctrl_mean_r,
        "excess_r": ex_r,
        "day_eq_excess_r": day_eq,
        "day_ci95": f"[{d_lo:+.3f},{d_hi:+.3f}]" if np.isfinite(d_lo) else "",
        "day_p": d_p,
        "wk_ci95": f"[{w_lo:+.3f},{w_hi:+.3f}]" if np.isfinite(w_lo) else "",
        "wk_p": w_p,
        "mean_hold_h": round(float(sig_df["hold_h"].mean()), 1),
    }
