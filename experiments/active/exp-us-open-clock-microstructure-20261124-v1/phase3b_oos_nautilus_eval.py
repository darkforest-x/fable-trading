"""Phase 3B (SINGLE-SHOT SEALED OOS BLIND TEST): NautilusTrader 1.231.0 evaluation of locked
Phase 3 US-open microstructure strategies & Phase 1 NY-session filter ablations.

Reads ``locked_rules.json`` (frozen strictly on IS in Phase 3A — NEVER modified after seeing OOS)
and runs a single-shot NautilusTrader 1.231.0 backtest on 5m bars with:
  1. OKX Lv1 real fees (Maker 2bp / Taker 5bp) + 0 / 10 / 15 bp slippage stress.
  2. Exact OHLC vs OLHC intrabar path sensitivity for all fixed-TP Stop-Hunt strategies.
  3. Dual controls:
       - 1:2 same-month, same-symbol, same-direction, same-risk/horizon matched random entries
       - Weekend / NYSE-holiday same-clock placebo trades (identical trigger on closed days)
  4. Paired UTC day- and ISO-week-clustered bootstrap 95% CIs & one-sided p-values
     (never reporting i.i.d. trade p-values alone).
  5. Single-shot sealed OOS test of IS-locked Phase 1 L3/S1 NY-session filters vs matched
     same-month same-direction random equal-count deletion controls + strict-margin hourly MTM.

Run with:
  /Users/zhangzc/.local/bin/nautilus-python experiments/active/exp-us-open-clock-microstructure-20261124-v1/phase3b_oos_nautilus_eval.py
"""
from __future__ import annotations

import json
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
import phase3a_microstructure_and_is_lock as p3a

from yoyo.layers.l3_backtest.nautilus_independent import ExitPolicy, run_native

CFG = json.loads((HERE / "config.json").read_text())
IS_START_MS = int(CFG["splits"]["is_start_ms"])
OOS_START_MS = int(CFG["splits"]["oos_start_ms"])
OOS_END_MS = int(CFG["splits"]["oos_end_ms"])
MAKER_FEE = float(CFG["costs"]["maker_fee"])
TAKER_FEE = float(CFG["costs"]["taker_fee"])
SLIP_GRID = [float(x) for x in CFG["costs"]["slippage_grid_bp"]]
MAJORS = tuple(CFG["universe"]["majors"])
N_BOOT = int(CFG["bootstrap"]["n_boot"])
SEED = int(CFG["bootstrap"]["seed"])

SH_POLICY_OHLC = ExitPolicy(
    trail_arm_r=float("inf"),
    target_from_entry=True,
    opposite_hour_exit=False,
    intrabar_path="OHLC",
    monotone_segments=True,
    round_trip_cost=0.0,
    fill_maker_fee=MAKER_FEE,
    fill_taker_fee=TAKER_FEE,
)

SH_POLICY_OLHC = ExitPolicy(
    trail_arm_r=float("inf"),
    target_from_entry=True,
    opposite_hour_exit=False,
    intrabar_path="OLHC",
    monotone_segments=True,
    round_trip_cost=0.0,
    fill_maker_fee=MAKER_FEE,
    fill_taker_fee=TAKER_FEE,
)

HORIZON_STOP_POLICY = ExitPolicy(
    trail_arm_r=1e6,
    trail_atr_multiple=4.0,
    opposite_hour_exit=False,
    round_trip_cost=0.0,
    fill_maker_fee=MAKER_FEE,
    fill_taker_fee=TAKER_FEE,
)


def cluster_bootstrap_mean_ci(
    df: pd.DataFrame,
    *,
    value_col: str = "eff_net_r",
    time_col: str = "confirm_close_ms",
    cluster: str = "day",
    n_boot: int = N_BOOT,
    seed: int = SEED,
) -> dict[str, float | int]:
    """Single-sample UTC day/week cluster bootstrap mean, 95% CI, and one-sided p (H0: mean <= 0)."""
    if df.empty:
        return {"mean": float("nan"), "eq_cluster_mean": float("nan"), "ci95_lo": float("nan"), "ci95_hi": float("nan"), "p_one": float("nan"), "n_clusters": 0}
    dt = pd.to_datetime(df[time_col].to_numpy(np.int64), unit="ms", utc=True)
    if cluster == "day":
        cid = dt.strftime("%Y-%m-%d").to_numpy(object)
    else:
        iso = dt.isocalendar()
        cid = (iso["year"].astype(str) + "-W" + iso["week"].astype(str).str.zfill(2)).to_numpy(object)
    tmp = pd.DataFrame({"cid": cid, "val": df[value_col].to_numpy(float)})
    grp = tmp.groupby("cid")["val"]
    sums = grp.sum().to_numpy(float)
    cnts = grp.count().to_numpy(float)
    nc = len(sums)
    if nc < 2:
        return {"mean": round(float(tmp["val"].mean()), 4), "eq_cluster_mean": round(float(tmp["val"].mean()), 4), "ci95_lo": float("nan"), "ci95_hi": float("nan"), "p_one": float("nan"), "n_clusters": nc}
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, nc, size=(n_boot, nc))
    bvals = sums[idx].sum(axis=1) / np.maximum(cnts[idx].sum(axis=1), 1.0)
    lo, hi = np.percentile(bvals, [2.5, 97.5])
    return {
        "mean": round(float(tmp["val"].mean()), 4),
        "eq_cluster_mean": round(float((sums / np.maximum(cnts, 1.0)).mean()), 4),
        "ci95_lo": round(float(lo), 4),
        "ci95_hi": round(float(hi), 4),
        "p_one": round(float(np.mean(bvals <= 0.0)), 4),
        "n_clusters": nc,
    }


def _build_strategy_specs_from_daily(
    daily_df: pd.DataFrame,
    locked_rules: dict[str, Any],
) -> pd.DataFrame:
    """Build causal trade specs (signal + closed-day placebo) from daily microstructure panel."""
    rows: list[dict[str, Any]] = []

    # 1. Stop-Hunt strategies
    for cfg in locked_rules["stophunt_candidates"]:
        sid = str(cfg["strategy_id"])
        univ = str(cfg["universe"])
        side_cfg = int(cfg["side"])
        d_filter = str(cfg["day_filter"])
        min_rng = float(cfg["min_ae_range_pct"])
        buf = float(cfg["stop_buffer_frac"])
        min_sf = float(cfg["min_stop_frac"])
        max_sf = float(cfg["max_stop_frac"])
        t_mode = str(cfg["target_mode"])
        t_r = float(cfg["target_r"]) if cfg.get("target_r") is not None else None
        max_et = str(cfg["max_exit_et"])
        exit_col = "ny_1130_ms" if max_et == "11:30" else "ny_1600_ms"

        if univ == "MAJORS":
            u_df = daily_df[daily_df["symbol"].isin(MAJORS)]
        elif univ == "TIER_TOP30":
            u_df = daily_df[daily_df["tier"] == 1]
        else:
            raise ValueError(f"Unknown universe: {univ}")
        u_df = u_df[u_df["ae_range_pct"] >= min_rng]

        for role, d_mask in (
            ("signal", u_df["is_clean_nyse_day"] if d_filter == "clean_nyse" else u_df["is_nyse_open"]),
            ("placebo_closed", ~u_df["is_nyse_open"]),
        ):
            sub = u_df[d_mask]
            sides_to_check = (-1, 1) if side_cfg == 0 else (side_cfg,)
            for s_val in sides_to_check:
                if s_val == -1:
                    hit = sub[sub["sh_short_entry_ms"] > 0]
                    for r in hit.itertuples(index=False):
                        em = int(r.sh_short_entry_ms)
                        xm = int(getattr(r, exit_col))
                        if xm <= em:
                            continue
                        raw_stop = float(r.sh_short_known_hi) * (1.0 + buf)
                        mid_px = 0.5 * (float(r.ae_high) + float(r.ae_low))
                        rows.append({
                            "strategy_id": sid,
                            "family": "stophunt",
                            "role": role,
                            "symbol": str(r.symbol),
                            "ny_date": str(r.ny_date),
                            "split": str(r.split),
                            "etf_era": str(r.etf_era),
                            "side": -1,
                            "confirm_close_ms": em,
                            "max_exit_ms": xm,
                            "raw_stop": raw_stop,
                            "min_stop_frac": min_sf,
                            "max_stop_frac": max_sf,
                            "target_mode": t_mode,
                            "target_r": t_r if t_r is not None else float("nan"),
                            "custom_target_px": mid_px if t_mode == "ae_midpoint" else float("nan"),
                        })
                else:
                    hit = sub[sub["sh_long_entry_ms"] > 0]
                    for r in hit.itertuples(index=False):
                        em = int(r.sh_long_entry_ms)
                        xm = int(getattr(r, exit_col))
                        if xm <= em:
                            continue
                        raw_stop = float(r.sh_long_known_lo) * (1.0 - buf)
                        mid_px = 0.5 * (float(r.ae_high) + float(r.ae_low))
                        rows.append({
                            "strategy_id": sid,
                            "family": "stophunt",
                            "role": role,
                            "symbol": str(r.symbol),
                            "ny_date": str(r.ny_date),
                            "split": str(r.split),
                            "etf_era": str(r.etf_era),
                            "side": 1,
                            "confirm_close_ms": em,
                            "max_exit_ms": xm,
                            "raw_stop": raw_stop,
                            "min_stop_frac": min_sf,
                            "max_stop_frac": max_sf,
                            "target_mode": t_mode,
                            "target_r": t_r if t_r is not None else float("nan"),
                            "custom_target_px": mid_px if t_mode == "ae_midpoint" else float("nan"),
                        })

    # 2. AE-vs-US direction strategies
    for cfg in locked_rules["ae_us_direction_candidates"]:
        sid = str(cfg["strategy_id"])
        univ = str(cfg["universe"])
        dir_sign = int(cfg["direction_sign"])
        min_bp = float(cfg["abs_ret_ae_min_bp"])
        sl_pct = float(cfg["sl_pct"])
        exit_col = "ny_1130_ms" if str(cfg["exit_et"]) == "11:30" else "ny_1600_ms"

        u_df = daily_df[daily_df["symbol"].isin(MAJORS)] if univ == "MAJORS" else daily_df[daily_df["tier"] == 1]
        u_df = u_df[u_df["ret_ae_bp"].abs() >= min_bp]

        for role, d_mask in (("signal", u_df["is_nyse_open"]), ("placebo_closed", ~u_df["is_nyse_open"])):
            sub = u_df[d_mask]
            for r in sub.itertuples(index=False):
                s_val = dir_sign if float(r.ret_ae_bp) > 0.0 else -dir_sign
                em = int(r.ny_0930_ms)
                xm = int(getattr(r, exit_col))
                if xm <= em:
                    continue
                rows.append({
                    "strategy_id": sid,
                    "family": "ae_us_dir",
                    "role": role,
                    "symbol": str(r.symbol),
                    "ny_date": str(r.ny_date),
                    "split": str(r.split),
                    "etf_era": str(r.etf_era),
                    "side": int(s_val),
                    "confirm_close_ms": em,
                    "max_exit_ms": xm,
                    "raw_stop": float("nan"),
                    "min_stop_frac": sl_pct,
                    "max_stop_frac": sl_pct,
                    "target_mode": "none",
                    "target_r": float("nan"),
                    "custom_target_px": float("nan"),
                })

    return pd.DataFrame(rows)


def _worker_run_symbol_phase3(
    task: tuple[str, float, int, pd.DataFrame, np.ndarray],
) -> pd.DataFrame:
    """Execute all Phase 3 strategy signals, closed-day placebos, and 1:2 matched controls on 5m via NautilusTrader."""
    sym, tick, dec, sym_specs, _open_0930_ms = task
    if sym_specs.empty:
        return pd.DataFrame()

    z = np.load(SHARED / "data_5m" / f"{sym}.npz")
    keep = (z["ts"] + lt.M5_MS) <= OOS_END_MS
    ts = z["ts"][keep]
    if len(ts) < 50:
        return pd.DataFrame()

    o, h, l, c = lt.snap_ohlc_to_tick(z["open"][keep], z["high"][keep], z["low"][keep], z["close"][keep], tick, dec)
    cm = ts + lt.M5_MS
    brk = np.flatnonzero(np.diff(ts) != lt.M5_MS) + 1
    blk = np.zeros(len(ts), dtype=np.int64)
    blk[brk] = 1
    blk = np.cumsum(blk)
    idx_by_cm = {int(t): i for i, t in enumerate(cm)}

    # Build UTC YYYY-MM lookup for 1:2 same-month same-symbol matched random controls
    dt_utc = pd.to_datetime(cm, unit="ms", utc=True)
    ym_arr = dt_utc.strftime("%Y-%m").to_numpy(object)
    ym_to_indices: dict[str, np.ndarray] = {}
    for ym_val, grp_i in pd.Series(np.arange(len(cm), dtype=np.int64)).groupby(ym_arr):
        ym_to_indices[str(ym_val)] = grp_i.to_numpy(np.int64)

    # Also build set of NYSE-open 09:30..11:30 windows to keep random controls clean of exact trigger bar
    sig_cm_by_strat: dict[str, set[int]] = {}
    for sid, g in sym_specs[sym_specs["role"] == "signal"].groupby("strategy_id"):
        sig_cm_by_strat[str(sid)] = set(g["confirm_close_ms"].to_numpy(np.int64).tolist())

    rng = np.random.default_rng(SEED + (abs(hash(sym)) % 100000))

    sh_entries: list[dict[str, Any]] = []
    ae_entries: list[dict[str, Any]] = []
    tid_counter = 0

    for r in sym_specs.itertuples(index=False):
        em = int(r.confirm_close_ms)
        xm = int(r.max_exit_ms)
        ei = idx_by_cm.get(em)
        if ei is None or ei + 1 >= len(ts) or blk[ei + 1] != blk[ei]:
            continue
        hold_bars = max(1, (xm - em) // lt.M5_MS)
        end_i = min(len(ts) - 1, ei + hold_bars)
        if blk[end_i] != blk[ei]:
            # Truncate strictly within same contiguous segment
            seg_end = int(np.searchsorted(blk, blk[ei], side="right")) - 1
            end_i = min(end_i, seg_end)
        if end_i <= ei:
            continue

        px = float(c[ei])
        side = int(r.side)
        fam = str(r.family)
        sid = str(r.strategy_id)
        role = str(r.role)

        if fam == "stophunt":
            cs = lt.compute_confirm_close_stop(
                side, px, float(r.raw_stop), tick, dec,
                min_stop_frac=float(r.min_stop_frac), max_stop_frac=float(r.max_stop_frac),
            )
            if cs is None:
                continue
            entry_px, stop_px, risk = cs
            if str(r.target_mode) == "fixed_2r":
                t_raw = entry_px + side * float(r.target_r) * risk
                tp_px = lt.align_tick(t_raw, tick, dec, "ceil" if side == 1 else "floor")
            else:
                tp_px = lt.align_tick(float(r.custom_target_px), tick, dec, "nearest")
            if side == 1 and tp_px <= entry_px + tick * (1.0 - 1e-7):
                continue
            if side == -1 and tp_px >= entry_px - tick * (1.0 - 1e-7):
                continue
            if tp_px <= tick:
                continue
            risk_frac = risk / entry_px
            tp_mult = abs(tp_px - entry_px) / risk
        else:
            sl_pct = float(r.min_stop_frac)
            entry_px = lt.align_tick(px, tick, dec, "nearest")
            if entry_px <= 2.0 * tick:
                continue
            if side == 1:
                stop_px = lt.align_tick(entry_px * (1.0 - sl_pct), tick, dec, "floor")
                risk = entry_px - stop_px
            else:
                stop_px = lt.align_tick(entry_px * (1.0 + sl_pct), tick, dec, "ceil")
                risk = stop_px - entry_px
            if stop_px <= 0.0 or risk < tick * (1.0 - 1e-7):
                continue
            tp_px = float("nan")
            risk_frac = risk / entry_px
            tp_mult = float("nan")

        tid_counter += 1
        gid = f"{sid}|{sym}|{r.ny_date}|{tid_counter:06d}"
        rec = {
            "trade_id": f"p3_{tid_counter:07d}",
            "group_id": gid,
            "strategy_id": sid,
            "family": fam,
            "role": role,
            "symbol": sym,
            "ny_date": str(r.ny_date),
            "split": str(r.split),
            "etf_era": str(r.etf_era),
            "entry_i": int(ei),
            "end_i": int(end_i),
            "block": int(blk[ei]),
            "side": side,
            "entry": entry_px,
            "stop": stop_px,
            "risk": risk,
            "target_price": tp_px,
            "confirm_close_ms": em,
        }
        if fam == "stophunt":
            sh_entries.append(rec)
        else:
            ae_entries.append(rec)

        # Generate 1:2 same-month, same-symbol, same-direction, same-risk/target/horizon matched controls
        if role == "signal":
            ym_key = str(ym_arr[ei])
            pool_idx = ym_to_indices.get(ym_key, np.empty(0, dtype=np.int64))
            if len(pool_idx) > 20:
                sig_set = sig_cm_by_strat.get(sid, set())
                # Filter valid indices inside the same split and avoiding +/- 2h of actual signal triggers
                cands = []
                for pi in rng.choice(pool_idx, size=min(40, len(pool_idx)), replace=False):
                    pi_i = int(pi)
                    if pi_i + hold_bars >= len(ts) or blk[pi_i + hold_bars] != blk[pi_i]:
                        continue
                    t_pi = int(cm[pi_i])
                    if (r.split == "IS" and t_pi >= OOS_START_MS) or (r.split == "OOS" and (t_pi < OOS_START_MS or t_pi >= OOS_END_MS)):
                        continue
                    if any(abs(t_pi - s_t) <= 2 * lt.H1_MS for s_t in sig_set):
                        continue
                    c_entry = lt.align_tick(float(c[pi_i]), tick, dec, "nearest")
                    if c_entry <= 2.0 * tick:
                        continue
                    if side == 1:
                        c_stop = lt.align_tick(c_entry * (1.0 - risk_frac), tick, dec, "floor")
                        c_risk = c_entry - c_stop
                    else:
                        c_stop = lt.align_tick(c_entry * (1.0 + risk_frac), tick, dec, "ceil")
                        c_risk = c_stop - c_entry
                    if c_stop <= 0.0 or c_risk < 2.0 * tick * (1.0 - 1e-7):
                        continue
                    if fam == "stophunt":
                        c_tp = lt.align_tick(c_entry + side * tp_mult * c_risk, tick, dec, "ceil" if side == 1 else "floor")
                        if (side == 1 and c_tp <= c_entry + tick * 0.9) or (side == -1 and c_tp >= c_entry - tick * 0.9) or c_tp <= tick:
                            continue
                    else:
                        c_tp = float("nan")
                    cands.append((pi_i, pi_i + hold_bars, int(blk[pi_i]), c_entry, c_stop, c_risk, c_tp, t_pi))
                    if len(cands) >= 2:
                        break
                for ci_entry, ci_end, ci_blk, ce, cs_px, cr, ctp, t_pi in cands:
                    tid_counter += 1
                    crec = {
                        "trade_id": f"p3_{tid_counter:07d}",
                        "group_id": gid,
                        "strategy_id": sid,
                        "family": fam,
                        "role": "ctrl_matched",
                        "symbol": sym,
                        "ny_date": str(r.ny_date),
                        "split": str(r.split),
                        "etf_era": str(r.etf_era),
                        "entry_i": ci_entry,
                        "end_i": ci_end,
                        "block": ci_blk,
                        "side": side,
                        "entry": ce,
                        "stop": cs_px,
                        "risk": cr,
                        "target_price": ctp,
                        "confirm_close_ms": t_pi,
                    }
                    if fam == "stophunt":
                        sh_entries.append(crec)
                    else:
                        ae_entries.append(crec)

    def _run_batch(entries: list[dict[str, Any]], policy: ExitPolicy, path_mode: str, has_tp: bool) -> pd.DataFrame:
        if not entries:
            return pd.DataFrame()
        edf = pd.DataFrame(entries)
        parts: list[pd.DataFrame] = []
        for blk_id, bg in edf.groupby("block"):
            blk_idx = np.flatnonzero(blk == blk_id)
            if len(blk_idx) < 2:
                continue
            blk_lo, blk_hi = int(blk_idx[0]), int(blk_idx[-1])
            windows = lt.merge_trade_windows(bg)
            for w_lo, w_hi, w_df in windows:
                w_lo, w_hi = max(blk_lo, int(w_lo)), min(blk_hi, int(w_hi))
                if w_hi <= w_lo:
                    continue
                sub_cm = cm[w_lo: w_hi + 1]
                frame = pd.DataFrame(
                    {"open": o[w_lo: w_hi + 1], "high": h[w_lo: w_hi + 1], "low": l[w_lo: w_hi + 1], "close": c[w_lo: w_hi + 1]},
                    index=pd.to_datetime(sub_cm, unit="ms", utc=True),
                )
                e_dict: dict[str, Any] = {
                    "trade_id": w_df["trade_id"].to_numpy(),
                    "entry_i": w_df["entry_i"].to_numpy(np.int64) - w_lo,
                    "side": w_df["side"].to_numpy(np.int64),
                    "entry": w_df["entry"].to_numpy(float),
                    "stop": w_df["stop"].to_numpy(float),
                    "risk": w_df["risk"].to_numpy(float),
                    "end_i": w_df["end_i"].to_numpy(np.int64) - w_lo,
                }
                if has_tp:
                    e_dict["target_price"] = w_df["target_price"].to_numpy(float)
                res_rows, _, _ = run_native(
                    frame, np.full(len(frame), np.nan, dtype=np.float64), np.zeros(len(frame), dtype=np.float64),
                    pd.DataFrame(e_dict), policy, tick=tick, symbol="TKN", execution_minutes=5, entry_order_mode="market",
                )
                res_rows["entry_ms"] = sub_cm[res_rows["entry_i"].to_numpy(np.int64)].astype(np.int64)
                res_rows["exit_ms"] = sub_cm[res_rows["exit_i"].to_numpy(np.int64)].astype(np.int64)
                res_rows["hold_h"] = (res_rows["exit_ms"] - res_rows["entry_ms"]) / float(lt.H1_MS)
                meta_cols = ["trade_id", "group_id", "strategy_id", "family", "role", "symbol", "ny_date", "split", "etf_era", "confirm_close_ms"]
                res_rows = res_rows.merge(w_df[meta_cols], on="trade_id", how="left")
                res_rows["path_mode"] = path_mode
                parts.append(res_rows)
        return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()

    out_frames: list[pd.DataFrame] = []
    if sh_entries:
        out_frames.append(_run_batch(sh_entries, SH_POLICY_OHLC, "OHLC", has_tp=True))
        out_frames.append(_run_batch(sh_entries, SH_POLICY_OLHC, "OLHC", has_tp=True))
    if ae_entries:
        out_frames.append(_run_batch(ae_entries, HORIZON_STOP_POLICY, "NA_NO_TP", has_tp=False))
    if not out_frames:
        return pd.DataFrame()
    return pd.concat([f for f in out_frames if not f.empty], ignore_index=True)


def evaluate_phase1_filters_oos(
    cal_df: pd.DataFrame,
    locked_rules: dict[str, Any],
) -> pd.DataFrame:
    """One-shot sealed OOS evaluation of IS-locked Phase 1 L3/S1 NY-session filters + strict-margin MTM."""
    p1 = pd.read_parquet(P1_DIR / "results_632_5m.parquet")
    p1_main = p1[
        (p1["kind"] == "signal")
        & (
            ((p1["scenario"] == "L3_1h_break_btc_bull_long") & (p1["exit_arm"] == "L3_h1_cloud_240h"))
            | ((p1["scenario"] == "S1_4h_break_reclaim_short") & (p1["exit_arm"] == "S1_tp5r_336h") & (p1["path_mode"] == "OHLC"))
        )
    ].copy().reset_index(drop=True)
    p1_ny = nyc.classify_timestamps_ny(p1_main["confirm_close_ms"].to_numpy(np.int64), cal_df)
    p1_main = pd.concat([p1_main, p1_ny], axis=1)

    filter_fns = {
        "drop_us_open_0930_1130": lambda d: (d["ny_session"] == "us_open_0930_1130").to_numpy(bool),
        "drop_us_open_plus_pre_0800_1130": lambda d: d["ny_session"].isin(["pre_us_0800_0930", "us_open_0930_1130"]).to_numpy(bool),
        "drop_macro_or_fomc_open_day": lambda d: (d["is_macro_0830"].astype("boolean").fillna(False).to_numpy(bool) | d["is_fomc"].astype("boolean").fillna(False).to_numpy(bool)) & d["is_nyse_open"].astype("boolean").fillna(False).to_numpy(bool),
        "drop_nyse_closed_weekend_hol": lambda d: ~d["is_nyse_open"].astype("boolean").fillna(False).to_numpy(bool),
        "drop_asia_1900_0200": lambda d: (d["ny_session"] == "asia_1900_0200").to_numpy(bool),
        "drop_europe_0200_0800": lambda d: (d["ny_session"] == "europe_0200_0800").to_numpy(bool),
    }

    # Build 1H price lookup for hourly MTM comparison
    used_syms = sorted(p1_main["symbol"].unique().tolist())
    px_lookup: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {}
    for sym in used_syms:
        z = np.load(SHARED / "data_1h" / f"{sym}.npz")
        px_lookup[sym] = (z["ts"] + lt.H1_MS, z["low"], z["high"], z["close"])

    ablation_rows: list[dict[str, Any]] = []
    for fcfg in locked_rules["phase1_ny_session_filters"]:
        scen = str(fcfg["scenario"])
        fid = str(fcfg["filter_id"])
        fn = filter_fns[fid]
        for sp, t_lo, t_hi in (("IS", IS_START_MS, OOS_START_MS), ("OOS", OOS_START_MS, OOS_END_MS), ("FULL", IS_START_MS, OOS_END_MS)):
            sub = p1_main[p1_main["scenario"] == scen]
            if sp != "FULL":
                sub = sub[sub["split"] == sp]
            sub = sub.reset_index(drop=True)
            dmask = fn(sub)
            res_del = p3a.matched_random_deletion_test(sub, dmask, n_mc=2000, seed=SEED)

            # Strict-margin portfolio MTM audit (baseline vs filtered, equal-risk 1.0%, OKX Lv1 0bp slip)
            base_in = lt.apply_friction_bp(sub, mkt_slip_bp=0.0)
            filt_in = lt.apply_friction_bp(sub[~dmask].reset_index(drop=True), mkt_slip_bp=0.0)
            s_base, t_base = lt.sim_portfolio(
                base_in, mode="risk", slots=6, long_risk_pct=0.01, short_risk_pct=0.01,
                enforce_margin_cap=True, init_eq=1000.0, period_start_ms=t_lo, period_end_ms=t_hi,
            )
            s_filt, t_filt = lt.sim_portfolio(
                filt_in, mode="risk", slots=6, long_risk_pct=0.01, short_risk_pct=0.01,
                enforce_margin_cap=True, init_eq=1000.0, period_start_ms=t_lo, period_end_ms=t_hi,
            )
            m_base = lt.compute_hourly_mtm_dd(t_base, px_lookup, init_eq=1000.0)
            m_filt = lt.compute_hourly_mtm_dd(t_filt, px_lookup, init_eq=1000.0)

            ablation_rows.append({
                "scenario": scen,
                "filter_id": fid,
                "split": sp,
                "is_locked_passed_p05": bool(fcfg["is_passed_p05"]),
                **res_del,
                "port_base_final_u": s_base["final_u"],
                "port_base_mtm_dd_pct": m_base["mtm_worst_dd_pct"],
                "port_filt_final_u": s_filt["final_u"],
                "port_filt_mtm_dd_pct": m_filt["mtm_worst_dd_pct"],
            })
    return pd.DataFrame(ablation_rows)


def main() -> int:
    t0 = time.time()
    workers = min(8, os.cpu_count() or 4)
    print(f"=== Phase 3B: Single-Shot NautilusTrader 1.231.0 Sealed OOS Eval (workers={workers}) ===", flush=True)

    locked_rules = json.loads((HERE / "locked_rules.json").read_text())
    cal_df = pd.read_parquet(HERE / "ny_calendar_enriched.parquet")
    daily_df = pd.read_parquet(HERE / "daily_coin_microstructure_632.parquet")
    manifest = pd.read_csv(SHARED / "universe_manifest.csv").set_index("symbol")

    print("1. Generating causal trade specs from locked_rules.json...", flush=True)
    specs_df = _build_strategy_specs_from_daily(daily_df, locked_rules)
    print(f"   Total raw signal + closed-day placebo specs: {len(specs_df)} across {specs_df['symbol'].nunique()} symbols", flush=True)

    open_0930_ms = cal_df.loc[cal_df["is_nyse_open"], "ny_0930_ms"].to_numpy(np.int64)
    tasks: list[tuple[str, float, int, pd.DataFrame, np.ndarray]] = []
    for sym, grp in specs_df.groupby("symbol"):
        m_row = manifest.loc[str(sym)]
        tasks.append((str(sym), float(m_row["tick"]), int(m_row["dec"]), grp.copy(), open_0930_ms))

    print(f"2. Executing all specs + 1:2 matched controls in NautilusTrader 1.231.0 ({len(tasks)} symbols)...", flush=True)
    parts: list[pd.DataFrame] = []
    with ProcessPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_worker_run_symbol_phase3, t) for t in tasks]
        for done, fut in enumerate(as_completed(futs), start=1):
            df_part = fut.result()
            if not df_part.empty:
                parts.append(df_part)
            if done % 50 == 0 or done == len(futs):
                print(f"   Completed {done}/{len(futs)} symbols ({time.time() - t0:.1f}s)", flush=True)

    trades_df = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()
    trades_df.to_parquet(HERE / "nautilus_trades_phase3.parquet", index=False)
    print(f"   Total NautilusTrader 1.231.0 executions: {len(trades_df)}", flush=True)

    # 3. Aggregate performance metrics across splits, eras, slippage levels, OHLC/OLHC, and dual controls
    print("3. Computing paired day/week cluster bootstrap, slippage stress & OHLC/OLHC audit...", flush=True)
    summary_rows: list[dict[str, Any]] = []
    for (sid, pmode), g_sp in trades_df.groupby(["strategy_id", "path_mode"]):
        for slip_bp in SLIP_GRID:
            g_slip = lt.apply_friction_bp(g_sp, mkt_slip_bp=slip_bp)
            for sp in ("IS", "OOS", "FULL", "pre_etf", "post_etf"):
                if sp == "FULL":
                    sub = g_slip
                elif sp in ("IS", "OOS"):
                    sub = g_slip[g_slip["split"] == sp]
                else:
                    sub = g_slip[g_slip["etf_era"] == sp]

                sig = sub[sub["role"] == "signal"]
                ctrl = sub[sub["role"] == "ctrl_matched"]
                plac = sub[sub["role"] == "placebo_closed"]
                if sig.empty:
                    continue

                er = sig["eff_net_r"].to_numpy(float)
                eb = sig["eff_notional_bp"].to_numpy(float)
                wins = er[er > 0]
                losses = er[er <= 0]
                pf = float(wins.sum() / abs(losses.sum())) if len(losses) and abs(losses.sum()) > 1e-12 else 999.0

                b_self_day = cluster_bootstrap_mean_ci(sig, value_col="eff_net_r", cluster="day", n_boot=N_BOOT, seed=SEED)
                b_self_wk = cluster_bootstrap_mean_ci(sig, value_col="eff_net_r", cluster="week", n_boot=N_BOOT, seed=SEED + 1)
                cb_day = lt.paired_cluster_bootstrap_diff_ci(sig, ctrl, value_col="eff_net_r", group_col="group_id", time_col="confirm_close_ms", cluster="day", n_boot=N_BOOT, seed=SEED + 2)
                cb_wk = lt.paired_cluster_bootstrap_diff_ci(sig, ctrl, value_col="eff_net_r", group_col="group_id", time_col="confirm_close_ms", cluster="week", n_boot=N_BOOT, seed=SEED + 3)

                # Placebo closed-day comparison (two-sample day cluster diff)
                sig_day_r = sig.groupby("ny_date")["eff_net_r"].mean().to_numpy(float)
                plac_day_r = plac.groupby("ny_date")["eff_net_r"].mean().to_numpy(float) if not plac.empty else np.empty(0)
                d_plac = p3a.two_sample_day_bootstrap_diff(sig_day_r, plac_day_r, n_boot=2000, seed=SEED + 4)

                summary_rows.append({
                    "strategy_id": str(sid),
                    "path_mode": str(pmode),
                    "slip_bp": slip_bp,
                    "split": sp,
                    "n_sig": len(sig),
                    "n_days": int(sig["ny_date"].nunique()),
                    "n_weeks": int(b_self_wk["n_clusters"]),
                    "n_ctrl": len(ctrl),
                    "n_placebo": len(plac),
                    "win_pct": round(float((er > 0).mean() * 100.0), 2),
                    "pf": round(pf, 3),
                    "mean_net_r": round(float(np.mean(er)), 4),
                    "mean_net_bp": round(float(np.mean(eb)), 2),
                    "sum_net_r": round(float(np.sum(er)), 2),
                    "self_day_ci95_lo": b_self_day["ci95_lo"],
                    "self_day_ci95_hi": b_self_day["ci95_hi"],
                    "self_day_p_one": b_self_day["p_one"],
                    "self_wk_ci95_lo": b_self_wk["ci95_lo"],
                    "self_wk_ci95_hi": b_self_wk["ci95_hi"],
                    "self_wk_p_one": b_self_wk["p_one"],
                    "ctrl_mean_r": round(float(ctrl["eff_net_r"].mean()), 4) if not ctrl.empty else float("nan"),
                    "excess_vs_ctrl_r": cb_day["paired_mean"],
                    "excess_day_ci95_lo": cb_day["ci95_lo"],
                    "excess_day_ci95_hi": cb_day["ci95_hi"],
                    "excess_day_p_one": cb_day["p_one_sided"],
                    "excess_wk_ci95_lo": cb_wk["ci95_lo"],
                    "excess_wk_ci95_hi": cb_wk["ci95_hi"],
                    "excess_wk_p_one": cb_wk["p_one_sided"],
                    "placebo_mean_r": round(float(plac["eff_net_r"].mean()), 4) if not plac.empty else float("nan"),
                    "diff_vs_placebo_day_eq_r": d_plac["diff"],
                    "diff_vs_placebo_p_two": d_plac["p_two_sided"],
                    "ambiguous_n": int(sig["ambiguous"].sum()) if "ambiguous" in sig.columns else 0,
                    "mean_hold_h": round(float(sig["hold_h"].mean()), 2),
                })
    strat_sum_df = pd.DataFrame(summary_rows)
    strat_sum_df.to_csv(HERE / "phase3_strategy_summary.csv", index=False)

    # 4. Evaluate IS-locked Phase 1 NY-session filters on sealed OOS
    print("4. Evaluating IS-locked Phase 1 L3/S1 NY-session filters on sealed OOS...", flush=True)
    filter_ablation_df = evaluate_phase1_filters_oos(cal_df, locked_rules)
    filter_ablation_df.to_csv(HERE / "phase3_filter_ablation.csv", index=False)

    # 5. Consolidate summary.json
    oos_headline = strat_sum_df[(strat_sum_df["split"].isin(["IS", "OOS"])) & (strat_sum_df["slip_bp"].isin([0.0, 10.0])) & (strat_sum_df["path_mode"].isin(["OHLC", "NA_NO_TP"]))]
    ohlc_olhc_diff = []
    for sid in sorted(strat_sum_df["strategy_id"].unique()):
        s_oh = strat_sum_df[(strat_sum_df["strategy_id"] == sid) & (strat_sum_df["path_mode"] == "OHLC") & (strat_sum_df["slip_bp"] == 0.0) & (strat_sum_df["split"] == "OOS")]
        s_ol = strat_sum_df[(strat_sum_df["strategy_id"] == sid) & (strat_sum_df["path_mode"] == "OLHC") & (strat_sum_df["slip_bp"] == 0.0) & (strat_sum_df["split"] == "OOS")]
        if len(s_oh) == 1 and len(s_ol) == 1:
            ohlc_olhc_diff.append({
                "strategy_id": sid,
                "oos_ohlc_mean_r": float(s_oh["mean_net_r"].iat[0]),
                "oos_olhc_mean_r": float(s_ol["mean_net_r"].iat[0]),
                "delta_r": round(float(s_ol["mean_net_r"].iat[0] - s_oh["mean_net_r"].iat[0]), 4),
                "oos_ambiguous_n": int(s_oh["ambiguous_n"].iat[0]),
            })

    summary = {
        "experiment_id": CFG["experiment_id"],
        "elapsed_sec": round(time.time() - t0, 2),
        "total_nautilus_executions": len(trades_df),
        "locked_rules": locked_rules,
        "oos_ohlc_vs_olhc_sensitivity": ohlc_olhc_diff,
        "strategy_is_oos_headline": oos_headline.to_dict("records"),
        "phase1_filter_ablation": filter_ablation_df.to_dict("records"),
    }
    (HERE / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))

    print(f"\n=== Phase 3B Complete in {time.time() - t0:.1f}s! ===", flush=True)
    print("\n--- Phase 3 NautilusTrader Strategy Summary (0bp slip, OHLC / NA_NO_TP) ---")
    cols = ["strategy_id", "split", "n_sig", "win_pct", "pf", "mean_net_r", "mean_net_bp", "excess_vs_ctrl_r", "excess_day_p_one", "excess_wk_p_one", "placebo_mean_r"]
    print(strat_sum_df[(strat_sum_df["slip_bp"] == 0.0) & (strat_sum_df["split"].isin(["IS", "OOS"])) & (strat_sum_df["path_mode"].isin(["OHLC", "NA_NO_TP"]))][cols].to_string(index=False))
    print("\n--- Phase 1 NY-Session Filter Ablation (IS vs OOS) ---")
    fcols = ["scenario", "filter_id", "split", "n_drop", "full_mean_r", "kept_mean_r", "excess_vs_rand_del_r", "rand_del_p_one", "day_boot_delta_p", "port_base_mtm_dd_pct", "port_filt_mtm_dd_pct"]
    print(filter_ablation_df[filter_ablation_df["split"].isin(["IS", "OOS"])][fcols].to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
