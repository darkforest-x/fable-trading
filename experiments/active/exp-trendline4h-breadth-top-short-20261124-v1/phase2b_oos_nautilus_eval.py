"""Phase 2B (SINGLE-SHOT OOS BLIND TEST): NautilusTrader 1.231.0 evaluation of locked 4H Breadth Top short rules.

Reads ``locked_rules.json`` (frozen strictly on IS in Phase 2A — NEVER modified after seeing OOS)
and runs a single-shot NautilusTrader 1.231.0 backtest across:
  1. Primary 5m NautilusTrader 1.231.0 execution:
     - Majors (BTCUSDT, ETHUSDT, SOLUSDT): ALL signal + 1:5 random_control + 1:3 surge_control events on 5m.
     - All 632 coins: ALL actual Breadth Top signal events on 5m (exact touched-alts & all-alts baskets + exact 5m funding).
  2. Full 632-coin & 680-coin (incl. 29 early delisted + 19 new 2026) 1H NautilusTrader 1.231.0 execution:
     - ALL signal + 1:5 random_control + 1:3 surge_control events across all 680 coins + exact historical funding.
     - Explicit paired 5m-vs-1H parity audit across every overlapping main632 signal trade (since there is no
       resting TP limit, 5m vs 1H differs only on rare opening-gap stops, quantified transparently in summary.json).
  3. Dual Benchmarks (strictly within the same IS/OOS split):
     - 1:5 Same-Period Random Short Controls (ex union signal ±24h)
     - 1:3 Matched Ordinary Surge-Day Controls (matched on causal 24h market return, 30d market trend,
       7d market volatility standardized strictly on IS mean/std, ex signal ±48h and strictly below breadth threshold)
  4. Real historical funding settlement (covered subset) + 0/10/15bp slippage stress + Bootstrap 95% CI.

Run with:
  /Users/zhangzc/.local/bin/nautilus-python experiments/active/exp-trendline4h-breadth-top-short-20261124-v1/phase2b_oos_nautilus_eval.py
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
sys.path.insert(0, str(SHARED))
sys.path.insert(0, str(ROOT))

import lib_trendline as lt

from yoyo.layers.l3_backtest.nautilus_independent import ExitPolicy, run_native

CFG = json.loads((HERE / "config.json").read_text())
IS_START_MS = int(CFG["splits"]["is_start_ms"])
OOS_START_MS = int(CFG["splits"]["oos_start_ms"])
OOS_END_MS = int(CFG["splits"]["oos_end_ms"])
MAKER_FEE = float(CFG["costs"]["maker_fee"])
TAKER_FEE = float(CFG["costs"]["taker_fee"])
MAJORS = ("BTCUSDT", "ETHUSDT", "SOLUSDT")
MAJORS_SET = set(MAJORS)

HORIZON_STOP_POLICY = ExitPolicy(
    trail_arm_r=1e6,
    trail_atr_multiple=4.0,
    opposite_hour_exit=False,
    round_trip_cost=0.0,
    fill_maker_fee=MAKER_FEE,
    fill_taker_fee=TAKER_FEE,
)

HORIZON_STOP_POLICY_1H = ExitPolicy(
    opposite_hour_exit=True,
    hour_exit_from_entry=True,
    round_trip_cost=0.0,
    fill_maker_fee=MAKER_FEE,
    fill_taker_fee=TAKER_FEE,
)


def apply_cooldown(raw_mask: np.ndarray, cooldown_bars: int) -> np.ndarray:
    out = np.zeros(len(raw_mask), dtype=bool)
    next_allowed = 0
    for i in range(len(raw_mask)):
        if raw_mask[i] and i >= next_allowed:
            out[i] = True
            next_allowed = i + cooldown_bars
    return out


def compute_rule_signals(panel: pd.DataFrame, rule: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    ev = str(rule["event_type"])
    metric = str(rule["metric"])
    shape = str(rule["shape"])
    thr = float(rule["threshold"])
    hold_bars = int(rule["hold_h"]) // 4
    pulse_mult = float(rule.get("pulse_mult", 2.0))

    if metric == "abs":
        vals = panel[f"n_{ev}"].to_numpy(float)
        base_ok = (panel["n_active_coins"].to_numpy(int) >= 20) & np.isfinite(vals)
    elif metric == "pct_active":
        vals = panel[f"pct_active_{ev}"].to_numpy(float)
        base_ok = (panel["n_active_coins"].to_numpy(int) >= 20) & np.isfinite(vals)
    elif metric == "pct_lined":
        vals = panel[f"pct_lined_{ev}"].to_numpy(float)
        base_ok = (panel["n_lined_coins"].to_numpy(int) >= 15) & np.isfinite(vals)
    else:
        raise ValueError(f"Unknown metric: {metric}")

    raw_cond = base_ok & (vals >= thr)
    if shape == "pulse":
        s = pd.Series(vals)
        prev6 = s.shift(1).rolling(6, min_periods=4).mean().to_numpy(float)
        prev1 = s.shift(1).to_numpy(float)
        raw_cond = raw_cond & np.isfinite(prev6) & (vals >= pulse_mult * np.maximum(prev6, 1e-6)) & (vals > prev1)

    cm = panel["confirmed_ms"].to_numpy(np.int64)
    # Apply causal cooldown continuously across the full [IS_START_MS, OOS_END_MS) timeline
    # so a trigger in late June 2025 cannot violate the 144h cooldown at the start of OOS.
    study_idx = np.flatnonzero((cm >= IS_START_MS) & (cm < OOS_END_MS))

    trig = np.zeros(len(panel), dtype=bool)
    if len(study_idx):
        trig[study_idx] = apply_cooldown(raw_cond[study_idx], hold_bars)
    return raw_cond, trig


def build_shared_random_pool(
    panel: pd.DataFrame,
    trig_union: np.ndarray,
    seed: int,
    *,
    cap_is: int = 350,
    cap_oos: int = 220,
) -> dict[str, list[int]]:
    rng = np.random.default_rng(seed)
    cm = panel["confirmed_ms"].to_numpy(np.int64)
    union_ts = cm[trig_union]
    far = np.ones(len(panel), dtype=bool)
    for st in union_ts:
        far &= (np.abs(cm - st) > 24 * lt.H1_MS)
    out: dict[str, list[int]] = {}
    for sp_name, sp_lo, sp_hi, cap in (("IS", IS_START_MS, OOS_START_MS, cap_is), ("OOS", OOS_START_MS, OOS_END_MS, cap_oos)):
        cand = np.flatnonzero((cm >= sp_lo) & (cm < sp_hi) & (panel["n_active_coins"].to_numpy(int) >= 20) & far)
        picked: list[int] = []
        picked_ts: list[int] = []
        for idx in rng.permutation(cand):
            t_c = int(cm[idx])
            if all(abs(t_c - pt) >= 24 * lt.H1_MS for pt in picked_ts):
                picked.append(int(idx))
                picked_ts.append(t_c)
                if len(picked) >= cap:
                    break
        out[sp_name] = picked
    return out


def build_controls_for_rule(
    panel: pd.DataFrame,
    rule: dict[str, Any],
    raw_cond: np.ndarray,
    trig_mask: np.ndarray,
    shared_rand_by_split: dict[str, list[int]],
) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    cm = panel["confirmed_ms"].to_numpy(np.int64)
    cov_cols = ["mkt_ret_24h", "mkt_trend_30d", "mkt_vol_7d"]
    X_raw = panel[cov_cols].to_numpy(float)

    # Standardize covariates strictly using IS mean & std (zero OOS leakage!)
    is_valid = (cm >= IS_START_MS) & (cm < OOS_START_MS) & np.all(np.isfinite(X_raw), axis=1)
    mu = np.mean(X_raw[is_valid], axis=0)
    sd = np.maximum(np.std(X_raw[is_valid], axis=0), 1e-6)
    Z = (X_raw - mu) / sd

    surge_ratio = int(CFG["controls"]["surge_ratio"])
    guard_surge_ms = 48 * lt.H1_MS
    min_sep_ms = 24 * lt.H1_MS

    events: list[dict[str, Any]] = []
    balance_rows: list[dict[str, Any]] = []

    for sp_name, sp_lo, sp_hi in (("IS", IS_START_MS, OOS_START_MS), ("OOS", OOS_START_MS, OOS_END_MS)):
        in_sp = (cm >= sp_lo) & (cm < sp_hi) & (panel["n_active_coins"].to_numpy(int) >= 20)
        sig_idx = np.flatnonzero(in_sp & trig_mask)
        if len(sig_idx) == 0:
            continue

        for si in sig_idx:
            events.append({
                "rule_id": rule["rule_id"],
                "split": sp_name,
                "kind": "signal",
                "event_ms": int(cm[si]),
                "panel_i": int(si),
                "matched_signal_ms": int(cm[si]),
                "match_dist": 0.0,
                "mkt_ret_24h": float(X_raw[si, 0]),
                "mkt_trend_30d": float(X_raw[si, 1]),
                "mkt_vol_7d": float(X_raw[si, 2]),
            })

        rand_ratio = int(CFG["controls"]["random_ratio"])
        rand_pool = shared_rand_by_split.get(sp_name, [])
        n_rand_target = min(len(rand_pool), rand_ratio * len(sig_idx))
        for ci in rand_pool[:n_rand_target]:
            events.append({
                "rule_id": rule["rule_id"],
                "split": sp_name,
                "kind": "random_control",
                "event_ms": int(cm[ci]),
                "panel_i": int(ci),
                "matched_signal_ms": -1,
                "match_dist": float("nan"),
                "mkt_ret_24h": float(X_raw[ci, 0]),
                "mkt_trend_30d": float(X_raw[ci, 1]),
                "mkt_vol_7d": float(X_raw[ci, 2]),
            })

        # 1:3 Surge-Matched Ordinary Surge Days (strictly NOT Breadth Top & >= 48h away from any signal)
        sig_times = cm[sig_idx]
        far_surge = np.ones(len(panel), dtype=bool)
        for st in sig_times:
            far_surge &= (np.abs(cm - st) > guard_surge_ms)
        valid_cov = np.all(np.isfinite(Z), axis=1)
        cand_surge = np.flatnonzero(in_sp & far_surge & (~raw_cond) & valid_cov)

        used_surge_ts: list[int] = []
        matched_ctrl_indices: list[int] = []
        matched_dists: list[float] = []

        for si in sig_idx:
            if not valid_cov[si] or len(cand_surge) == 0:
                continue
            dists = np.linalg.norm(Z[cand_surge] - Z[si][None, :], axis=1)
            picked = 0
            for o_idx in np.argsort(dists):
                ci = int(cand_surge[o_idx])
                t_c = int(cm[ci])
                if all(abs(t_c - prev_t) >= min_sep_ms for prev_t in used_surge_ts):
                    d_val = float(dists[o_idx])
                    used_surge_ts.append(t_c)
                    matched_ctrl_indices.append(ci)
                    matched_dists.append(d_val)
                    events.append({
                        "rule_id": rule["rule_id"],
                        "split": sp_name,
                        "kind": "surge_control",
                        "event_ms": t_c,
                        "panel_i": ci,
                        "matched_signal_ms": int(cm[si]),
                        "match_dist": round(d_val, 4),
                        "mkt_ret_24h": float(X_raw[ci, 0]),
                        "mkt_trend_30d": float(X_raw[ci, 1]),
                        "mkt_vol_7d": float(X_raw[ci, 2]),
                    })
                    picked += 1
                    if picked >= surge_ratio:
                        break

        if matched_ctrl_indices:
            sig_cov = X_raw[sig_idx[valid_cov[sig_idx]]]
            ctrl_cov = X_raw[matched_ctrl_indices]
            row_bal: dict[str, Any] = {
                "rule_id": rule["rule_id"],
                "split": sp_name,
                "n_signals": len(sig_idx),
                "n_surge_controls": len(matched_ctrl_indices),
                "mean_z_dist": round(float(np.mean(matched_dists)), 4),
                "max_z_dist": round(float(np.max(matched_dists)), 4),
            }
            for k, col in enumerate(cov_cols):
                s_m, s_s = float(np.mean(sig_cov[:, k])), float(np.std(sig_cov[:, k]))
                c_m, c_s = float(np.mean(ctrl_cov[:, k])), float(np.std(ctrl_cov[:, k]))
                pooled = math.sqrt(0.5 * (s_s * s_s + c_s * c_s)) if (s_s > 0 or c_s > 0) else 1e-6
                row_bal[f"{col}_sig_mean"] = round(s_m * 100.0, 3)
                row_bal[f"{col}_ctrl_mean"] = round(c_m * 100.0, 3)
                row_bal[f"{col}_smd"] = round((s_m - c_m) / max(pooled, 1e-9), 3)
            balance_rows.append(row_bal)

    return pd.DataFrame(events), balance_rows


def _worker_run_symbol_shorts(
    task: tuple[str, str, float, int, list[tuple[int, int, float]], str, list[str]],
) -> pd.DataFrame:
    sym, pool, tick, dec, unique_specs, resolution, fund_months = task
    if not unique_specs:
        return pd.DataFrame()

    if resolution == "5m":
        z = np.load(SHARED / "data_5m" / f"{sym}.npz")
        step_ms, exec_min, bars_per_hour = lt.M5_MS, 5, 12
        policy = HORIZON_STOP_POLICY
    else:
        z = np.load(SHARED / "data_1h" / f"{sym}.npz")
        step_ms, exec_min, bars_per_hour = lt.H1_MS, 60, 1
        policy = HORIZON_STOP_POLICY_1H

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
    idx_by_close = {int(t): i for i, t in enumerate(cm)}

    z4 = np.load(SHARED / "data_4h" / f"{sym}.npz")
    ts4, c4 = z4["ts"], z4["close"]
    ret4_by_cm: dict[int, float] = {}
    if len(ts4) > 1:
        for i in range(1, len(ts4)):
            if int(ts4[i]) - int(ts4[i - 1]) == lt.H4_MS and c4[i - 1] > 0:
                ret4_by_cm[int(ts4[i]) + lt.H4_MS] = float(c4[i] / c4[i - 1] - 1.0)

    entries_list: list[dict[str, Any]] = []
    for k, (ev_ms, hold_h, sl_pct) in enumerate(unique_specs):
        ei = idx_by_close.get(int(ev_ms))
        if ei is None or ei + 1 >= len(ts) or blk[ei + 1] != blk[ei]:
            continue
        px = float(c[ei])
        if px <= 2.0 * tick:
            continue
        stop = lt.align_tick(px * (1.0 + sl_pct), tick, dec, "ceil")
        risk = stop - px
        if risk < tick * (1.0 - 1e-7):
            continue
        entries_list.append({
            "trade_id": f"p2_{resolution}_{sym}_{k:05d}",
            "event_ms": int(ev_ms),
            "hold_h_cfg": int(hold_h),
            "sl_pct_cfg": float(sl_pct),
            "entry_i": int(ei),
            "block": int(blk[ei]),
            "side": -1,
            "entry": px,
            "stop": stop,
            "risk": risk,
            "end_i_req": int(ei) + int(hold_h) * bars_per_hour,
            "ret4_at_event": ret4_by_cm.get(int(ev_ms), float("nan")),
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
                w_df[["trade_id", "event_ms", "hold_h_cfg", "sl_pct_cfg", "ret4_at_event"]],
                on="trade_id", how="left",
            )
            out_parts.append(res_rows)

    if not out_parts:
        return pd.DataFrame()
    full = pd.concat(out_parts, ignore_index=True)
    full["symbol"] = sym
    full["pool"] = pool

    # Attach exact historical funding on both 5m and 1H runs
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
        cov, cbp, _ = lt.compute_trade_real_funding_bp(int(r.entry_ms), int(r.exit_ms), -1, f_times, f_rates, f_mset)
        covs.append(cov)
        fbps.append(cbp)
    full["funding_covered"] = covs
    full["real_funding_cost_bp"] = fbps

    keep = [
        "symbol", "pool", "event_ms", "hold_h_cfg", "sl_pct_cfg", "ret4_at_event",
        "entry_ms", "exit_ms", "hold_h", "entry", "stop", "exit_price", "reason",
        "net_r", "net_notional_bp", "funding_covered", "real_funding_cost_bp",
    ]
    return full[[c for c in keep if c in full.columns]]


def bootstrap_event_diff(sig_vals: np.ndarray, ctrl_vals: np.ndarray, n_boot: int = 3000, seed: int = 20261124) -> tuple[float, float, float]:
    if len(sig_vals) < 2 or len(ctrl_vals) < 2:
        return float("nan"), float("nan"), float("nan")
    rng = np.random.default_rng(seed)
    s_idx = rng.integers(0, len(sig_vals), size=(n_boot, len(sig_vals)))
    c_idx = rng.integers(0, len(ctrl_vals), size=(n_boot, len(ctrl_vals)))
    diffs = sig_vals[s_idx].mean(axis=1) - ctrl_vals[c_idx].mean(axis=1)
    lo, hi = np.percentile(diffs, [2.5, 97.5])
    p_one = float(np.mean(diffs <= 0.0))
    return round(float(lo), 3), round(float(hi), 3), round(p_one, 4)


def aggregate_event_baskets(
    events_df: pd.DataFrame,
    fills_df: pd.DataFrame,
    ev4_df: pd.DataFrame,
    rules_list: list[dict[str, Any]],
) -> pd.DataFrame:
    touched_map: dict[tuple[str, int], set[str]] = {}
    for ev_type, col in (("touch", "is_touch"), ("break_close", "is_break_close"), ("contact", "is_contact")):
        sub = ev4_df[ev4_df[col].astype(bool)]
        for cm, g in sub.groupby("confirmed_ms"):
            touched_map[(ev_type, int(cm))] = set(g["symbol"]) - MAJORS_SET

    fills_by_key = {k: g for k, g in fills_df.groupby(["event_ms", "hold_h_cfg", "sl_pct_cfg"])}
    rule_by_id = {r["rule_id"]: r for r in rules_list}

    # First pass: record exact touched-alt counts for every signal episode so surge_control
    # uses exact matched-K top-movers and random_control uses split median K (never hardcoded 25!).
    sig_k_by_key: dict[tuple[str, int], int] = {}
    sig_k_by_rule_split: dict[tuple[str, str], list[int]] = {}
    for ev in events_df[events_df["kind"] == "signal"].itertuples(index=False):
        rule = rule_by_id[str(ev.rule_id)]
        g = fills_by_key.get((int(ev.event_ms), int(rule["hold_h"]), float(rule["sl_pct"])))
        if g is None or g.empty:
            continue
        alts_g = g[~g["symbol"].isin(MAJORS_SET)]
        tset = touched_map.get((str(rule["event_type"]), int(ev.event_ms)), set())
        k_t = int(alts_g["symbol"].isin(tset).sum())
        if k_t > 0:
            sig_k_by_key[(str(ev.rule_id), int(ev.event_ms))] = k_t
            sig_k_by_rule_split.setdefault((str(ev.rule_id), str(ev.split)), []).append(k_t)
    med_k_by_rule_split: dict[tuple[str, str], int] = {
        k: max(1, round(float(np.median(v)))) for k, v in sig_k_by_rule_split.items()
    }

    def _build_target_row(ev: Any, tname: str, sub_g: pd.DataFrame) -> dict[str, Any] | None:
        if sub_g.empty:
            return None
        bp_0 = sub_g["net_notional_bp"].to_numpy(float)
        ret0 = float(np.mean(bp_0)) / 100.0
        ret10 = float(np.mean(bp_0 - 20.0)) / 100.0
        ret15 = float(np.mean(bp_0 - 30.0)) / 100.0
        stop_rate = float((sub_g["reason"].astype(int) == 1).mean() * 100.0)
        fc = sub_g["funding_covered"].astype(bool)
        fund_cov_pct = float(fc.mean() * 100.0)
        mean_fund_bp = float(np.mean(sub_g.loc[fc, "real_funding_cost_bp"].to_numpy(float))) if fc.any() else np.nan
        ret0_after_fund = (
            float(np.mean(sub_g.loc[fc, "net_notional_bp"].to_numpy(float) - sub_g.loc[fc, "real_funding_cost_bp"].to_numpy(float))) / 100.0
            if fc.any() else np.nan
        )
        return {
            "rule_id": str(ev.rule_id),
            "split": str(ev.split),
            "kind": str(ev.kind),
            "event_ms": int(ev.event_ms),
            "matched_signal_ms": int(ev.matched_signal_ms),
            "target": tname,
            "n_coins": len(sub_g),
            "ret_pct_0slip": ret0,
            "ret_pct_10slip": ret10,
            "ret_pct_15slip": ret15,
            "stop_hit_pct": stop_rate,
            "fund_cov_pct": fund_cov_pct,
            "mean_real_fund_bp": mean_fund_bp,
            "ret_pct_covered_after_fund": ret0_after_fund,
        }

    event_rows: list[dict[str, Any]] = []
    for ev in events_df.itertuples(index=False):
        rule = rule_by_id[str(ev.rule_id)]
        g = fills_by_key.get((int(ev.event_ms), int(rule["hold_h"]), float(rule["sl_pct"])))
        if g is None or g.empty:
            continue

        for m in MAJORS:
            row = _build_target_row(ev, m, g[g["symbol"] == m])
            if row is not None:
                event_rows.append(row)
        maj_row = _build_target_row(ev, "MAJORS_EW", g[g["symbol"].isin(MAJORS_SET)])
        if maj_row is not None:
            event_rows.append(maj_row)

        alts_g = g[~g["symbol"].isin(MAJORS_SET)]
        all_row = _build_target_row(ev, "ALL_ALTS_EW", alts_g)
        if all_row is not None:
            event_rows.append(all_row)

        tset = touched_map.get((str(rule["event_type"]), int(ev.event_ms)), set())
        if str(ev.kind) == "signal":
            t_sub = alts_g[alts_g["symbol"].isin(tset)]
        else:
            valid_r = alts_g[np.isfinite(alts_g["ret4_at_event"])]
            if str(ev.kind) == "surge_control":
                k_target = sig_k_by_key.get(
                    (str(ev.rule_id), int(ev.matched_signal_ms)),
                    med_k_by_rule_split.get((str(ev.rule_id), str(ev.split)), 10),
                )
            else:
                k_target = med_k_by_rule_split.get((str(ev.rule_id), str(ev.split)), 10)
            t_sub = valid_r.nlargest(min(k_target, len(valid_r)), "ret4_at_event")
        t_row = _build_target_row(ev, "TOUCHED_ALTS_EW", t_sub)
        if t_row is not None:
            event_rows.append(t_row)

    return pd.DataFrame(event_rows)


def summarize_phase2_baskets(ev_baskets: pd.DataFrame, cohort_label: str) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for sp in ("FULL", "IS", "OOS"):
        sp_df = ev_baskets if sp == "FULL" else ev_baskets[ev_baskets["split"] == sp]
        for (rule_id, target), g in sp_df.groupby(["rule_id", "target"], sort=True):
            sig = g[g["kind"] == "signal"]
            rnd = g[g["kind"] == "random_control"]
            srg = g[g["kind"] == "surge_control"]
            if sig.empty:
                continue
            s0 = sig["ret_pct_0slip"].to_numpy(float)
            s10 = sig["ret_pct_10slip"].to_numpy(float)
            s15 = sig["ret_pct_15slip"].to_numpy(float)
            r0 = rnd["ret_pct_0slip"].to_numpy(float)
            g0 = srg["ret_pct_0slip"].to_numpy(float)

            ci_r_lo, ci_r_hi, p_r = bootstrap_event_diff(s0, r0) if len(r0) else (np.nan, np.nan, np.nan)
            ci_s_lo, ci_s_hi, p_s = bootstrap_event_diff(s0, g0) if len(g0) else (np.nan, np.nan, np.nan)

            wins = s0[s0 > 0]
            losses = -s0[s0 <= 0]
            pf = float(wins.sum() / losses.sum()) if len(losses) and losses.sum() > 0 else float("inf")
            cov_sub = sig[np.isfinite(sig["ret_pct_covered_after_fund"])]

            rows.append({
                "cohort": cohort_label,
                "rule_id": rule_id,
                "split": sp,
                "target": target,
                "n_sig_events": len(sig),
                "n_rand_events": len(rnd),
                "n_surge_events": len(srg),
                "avg_coins_per_event": round(float(sig["n_coins"].mean()), 1),
                "avg_coins_ctrl_surge": round(float(srg["n_coins"].mean()), 1) if len(srg) else np.nan,
                "sig_win_pct": round(float((s0 > 0).mean() * 100.0), 1),
                "sig_pf": round(min(pf, 99.0), 3),
                "sig_mean_ret_0slip_pct": round(float(s0.mean()), 3),
                "sig_median_ret_0slip_pct": round(float(np.median(s0)), 3),
                "sig_mean_ret_10slip_pct": round(float(s10.mean()), 3),
                "sig_mean_ret_15slip_pct": round(float(s15.mean()), 3),
                "sig_stop_hit_pct": round(float(sig["stop_hit_pct"].mean()), 1),
                "rand_mean_ret_0slip_pct": round(float(r0.mean()), 3) if len(r0) else np.nan,
                "excess_vs_rand_pct": round(float(s0.mean() - r0.mean()), 3) if len(r0) else np.nan,
                "excess_vs_rand_ci95_lo": ci_r_lo,
                "excess_vs_rand_ci95_hi": ci_r_hi,
                "excess_vs_rand_p": p_r,
                "surge_mean_ret_0slip_pct": round(float(g0.mean()), 3) if len(g0) else np.nan,
                "excess_vs_surge_pct": round(float(s0.mean() - g0.mean()), 3) if len(g0) else np.nan,
                "excess_vs_surge_ci95_lo": ci_s_lo,
                "excess_vs_surge_ci95_hi": ci_s_hi,
                "excess_vs_surge_p": p_s,
                "mean_real_fund_bp": round(float(cov_sub["mean_real_fund_bp"].mean()), 2) if len(cov_sub) else np.nan,
                "sig_ret_covered_after_fund_pct": round(float(cov_sub["ret_pct_covered_after_fund"].mean()), 3) if len(cov_sub) else np.nan,
            })
    return pd.DataFrame(rows)


def main() -> int:
    t0 = time.time()
    workers = min(9, os.cpu_count() or 4)
    print(f"=== Phase 2B (SINGLE-SHOT BLIND OOS): NautilusTrader 1.231.0 Breadth Top Short (workers={workers}) ===", flush=True)

    lock_path = HERE / "locked_rules.json"
    assert lock_path.exists(), "locked_rules.json not found!"
    rules_list: list[dict[str, Any]] = json.loads(lock_path.read_text())["rules"]
    rule_by_id = {r["rule_id"]: r for r in rules_list}

    manifest = pd.read_csv(SHARED / "universe_manifest.csv")
    funding_cov = json.loads((SHARED / "funding_coverage.json").read_text())
    panel_632 = pd.read_parquet(SHARED / "breadth_4h_panel_main632.parquet")
    panel_680 = pd.read_parquet(SHARED / "breadth_4h_panel_all680.parquet")
    ev4_632 = pd.read_parquet(SHARED / "v19_events_4h_main632.parquet")
    ev4_680 = pd.read_parquet(SHARED / "v19_events_4h_all680.parquet")

    base_seed = int(CFG["controls"]["seed"])
    rand_ratio = int(CFG["controls"]["random_ratio"])

    # 1. Build 632 & 680 signal + true 1:5 random_control + 1:3 surge_control clocks
    raw_trig_632 = [compute_rule_signals(panel_632, r) for r in rules_list]
    union_632 = np.zeros(len(panel_632), dtype=bool)
    cm632 = panel_632["confirmed_ms"].to_numpy(np.int64)
    max_is_632, max_oos_632 = 0, 0
    for _, tr in raw_trig_632:
        union_632 |= tr
        max_is_632 = max(max_is_632, int((tr & (cm632 >= IS_START_MS) & (cm632 < OOS_START_MS)).sum()))
        max_oos_632 = max(max_oos_632, int((tr & (cm632 >= OOS_START_MS) & (cm632 < OOS_END_MS)).sum()))
    shared_rand_632 = build_shared_random_pool(
        panel_632, union_632, seed=base_seed + 77,
        cap_is=max(320, rand_ratio * max_is_632),
        cap_oos=max(200, rand_ratio * max_oos_632),
    )

    all_events_632, all_balance = [], []
    for rule, (raw_c, trig) in zip(rules_list, raw_trig_632):
        ev_df, bal = build_controls_for_rule(panel_632, rule, raw_c, trig, shared_rand_632)
        all_events_632.append(ev_df)
        all_balance.extend(bal)
        print(
            f"   [{rule['rule_id']}] main632: IS={int(((ev_df.kind=='signal')&(ev_df.split=='IS')).sum())}, "
            f"OOS={int(((ev_df.kind=='signal')&(ev_df.split=='OOS')).sum())}, total={len(ev_df)}",
            flush=True,
        )
    events_632_df = pd.concat(all_events_632, ignore_index=True)
    events_632_df.to_csv(HERE / "events_and_controls_632.csv", index=False)
    pd.DataFrame(all_balance).to_csv(HERE / "surge_control_balance.csv", index=False)

    raw_trig_680 = [compute_rule_signals(panel_680, r) for r in rules_list]
    union_680 = np.zeros(len(panel_680), dtype=bool)
    cm680 = panel_680["confirmed_ms"].to_numpy(np.int64)
    max_is_680, max_oos_680 = 0, 0
    for _, tr in raw_trig_680:
        union_680 |= tr
        max_is_680 = max(max_is_680, int((tr & (cm680 >= IS_START_MS) & (cm680 < OOS_START_MS)).sum()))
        max_oos_680 = max(max_oos_680, int((tr & (cm680 >= OOS_START_MS) & (cm680 < OOS_END_MS)).sum()))
    shared_rand_680 = build_shared_random_pool(
        panel_680, union_680, seed=base_seed + 577,
        cap_is=max(320, rand_ratio * max_is_680),
        cap_oos=max(200, rand_ratio * max_oos_680),
    )

    all_events_680, overlap_audit = [], []
    for rule, (raw_c680, trig680) in zip(rules_list, raw_trig_680):
        ev680, _ = build_controls_for_rule(panel_680, rule, raw_c680, trig680, shared_rand_680)
        all_events_680.append(ev680)
        s632 = set(events_632_df.loc[(events_632_df["rule_id"] == rule["rule_id"]) & (events_632_df["kind"] == "signal"), "event_ms"])
        s680 = set(ev680.loc[ev680["kind"] == "signal", "event_ms"])
        overlap_audit.append({
            "rule_id": rule["rule_id"],
            "n_sig_632": len(s632),
            "n_sig_680": len(s680),
            "exact_overlap": len(s632 & s680),
            "jaccard_pct": round(len(s632 & s680) / max(len(s632 | s680), 1) * 100.0, 1),
        })
    events_680_df = pd.concat(all_events_680, ignore_index=True)

    # Deduplicate specs
    all_specs_632 = sorted({
        (int(r.event_ms), int(rule_by_id[str(r.rule_id)]["hold_h"]), float(rule_by_id[str(r.rule_id)]["sl_pct"]))
        for r in events_632_df.itertuples(index=False)
    })
    sig_only_specs_632 = sorted({
        (int(r.event_ms), int(rule_by_id[str(r.rule_id)]["hold_h"]), float(rule_by_id[str(r.rule_id)]["sl_pct"]))
        for r in events_632_df[events_632_df["kind"] == "signal"].itertuples(index=False)
    })
    all_specs_680 = sorted({
        (int(r.event_ms), int(rule_by_id[str(r.rule_id)]["hold_h"]), float(rule_by_id[str(r.rule_id)]["sl_pct"]))
        for r in events_680_df.itertuples(index=False)
    })
    union_specs_1h = sorted(set(all_specs_632) | set(all_specs_680))
    print(f"   Unique specs: 632_signal_5m={len(sig_only_specs_632)}, 632_all={len(all_specs_632)}, union_680_1h={len(union_specs_1h)}", flush=True)

    # 2. Primary 5m NautilusTrader run: Majors get ALL specs; 629 alts get ALL actual signal specs (exact 5m)
    print("2. Running 5m NautilusTrader 1.231.0 (Majors all specs + 629 alts all signal specs)...", flush=True)
    t_5m = time.time()
    m632 = manifest[manifest["pool"] == "main632"].sort_values("symbol")
    tasks_5m = [
        (
            str(r.symbol),
            "main632",
            float(r.tick),
            int(r.dec),
            all_specs_632 if str(r.symbol) in MAJORS_SET else sig_only_specs_632,
            "5m",
            funding_cov.get(str(r.symbol), []),
        )
        for r in m632.itertuples(index=False)
    ]
    fills_5m_parts: list[pd.DataFrame] = []
    with ProcessPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_worker_run_symbol_shorts, t) for t in tasks_5m]
        for done, fut in enumerate(as_completed(futs), start=1):
            df_p = fut.result()
            if not df_p.empty:
                fills_5m_parts.append(df_p)
            if done % 150 == 0 or done == len(futs):
                print(f"   5m Nautilus progress: {done}/{len(futs)} ({time.time() - t_5m:.1f}s)", flush=True)
    fills_5m = pd.concat(fills_5m_parts, ignore_index=True)
    fills_5m.to_parquet(HERE / "fills_632_5m_core.parquet", index=False)
    print(f"   Completed 5m core Nautilus: {len(fills_5m)} executions in {time.time() - t_5m:.1f}s", flush=True)

    # 3. Full 680-coin 1H NautilusTrader run across ALL union specs (632 + delisted29 + new2026_19, signals + random + surge!)
    print("3. Running full 680-coin 1H NautilusTrader 1.231.0 across ALL signal + random + surge specs...", flush=True)
    t_1h = time.time()
    tasks_1h = [
        (str(r.symbol), str(r.pool), float(r.tick), int(r.dec), union_specs_1h, "1H", funding_cov.get(str(r.symbol), []))
        for r in manifest.sort_values("symbol").itertuples(index=False)
    ]
    fills_1h_parts: list[pd.DataFrame] = []
    with ProcessPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_worker_run_symbol_shorts, t) for t in tasks_1h]
        for done, fut in enumerate(as_completed(futs), start=1):
            df_p = fut.result()
            if not df_p.empty:
                fills_1h_parts.append(df_p)
            if done % 170 == 0 or done == len(futs):
                print(f"   680-coin 1H Nautilus progress: {done}/{len(futs)} ({time.time() - t_1h:.1f}s)", flush=True)
    fills_680_1h = pd.concat(fills_1h_parts, ignore_index=True)
    fills_680_1h.to_parquet(HERE / "fills_680_1h_all.parquet", index=False)
    print(f"   Completed 680-coin 1H Nautilus: {len(fills_680_1h)} executions in {time.time() - t_1h:.1f}s", flush=True)

    # 4. Exact paired 5m-vs-1H parity audit across every overlapping main632 trade
    fills_632_1h = fills_680_1h[fills_680_1h["pool"] == "main632"]
    join_keys = ["symbol", "event_ms", "hold_h_cfg", "sl_pct_cfg"]
    parity_m = fills_5m[join_keys + ["net_notional_bp", "reason"]].merge(
        fills_632_1h[join_keys + ["net_notional_bp", "reason"]],
        on=join_keys, suffixes=("_5m", "_1h"),
    )
    diff_bp = parity_m["net_notional_bp_5m"] - parity_m["net_notional_bp_1h"]
    parity_audit = {
        "n_paired_trades": len(parity_m),
        "mean_ret_5m_pct": round(float(parity_m["net_notional_bp_5m"].mean() / 100.0), 4),
        "mean_ret_1h_pct": round(float(parity_m["net_notional_bp_1h"].mean() / 100.0), 4),
        "mean_diff_bp": round(float(diff_bp.mean()), 3),
        "median_abs_diff_bp": round(float(np.median(np.abs(diff_bp))), 3),
        "exact_reason_match_pct": round(float((parity_m["reason_5m"] == parity_m["reason_1h"]).mean() * 100.0), 3),
    }
    print(f"   5m vs 1H paired parity ({parity_audit['n_paired_trades']} trades): mean_diff={parity_audit['mean_diff_bp']}bp, reason_match={parity_audit['exact_reason_match_pct']}%", flush=True)

    # Combine 5m exact fills (for Majors all specs + 629 alts all signal specs) with 1H control fills for main632 primary table
    sig_keys_set = set(zip(fills_5m["symbol"], fills_5m["event_ms"], fills_5m["hold_h_cfg"], fills_5m["sl_pct_cfg"]))
    is_in_5m = [
        (s, e, h, sl) in sig_keys_set
        for s, e, h, sl in zip(fills_632_1h["symbol"], fills_632_1h["event_ms"], fills_632_1h["hold_h_cfg"], fills_632_1h["sl_pct_cfg"])
    ]
    fills_632_hybrid5m = pd.concat([fills_5m, fills_632_1h[~np.array(is_in_5m, dtype=bool)]], ignore_index=True)

    ev_baskets_632 = aggregate_event_baskets(events_632_df, fills_632_hybrid5m, ev4_632, rules_list)
    ev_baskets_632.to_csv(HERE / "event_baskets_632_5m.csv", index=False)
    sum_632 = summarize_phase2_baskets(ev_baskets_632, "main632_5m")

    ev_baskets_680 = aggregate_event_baskets(events_680_df, fills_680_1h, ev4_680, rules_list)
    ev_baskets_680.to_csv(HERE / "event_baskets_680_1h.csv", index=False)
    sum_680 = summarize_phase2_baskets(ev_baskets_680, "all680_1h")

    # Delisted 29 explicit short contribution
    delisted_fills = fills_680_1h[fills_680_1h["pool"] == "delisted29"]
    delisted_sig_events = events_680_df[events_680_df["kind"] == "signal"]
    delisted_audit = []
    for rule in rules_list:
        r_ev = set(delisted_sig_events.loc[delisted_sig_events["rule_id"] == rule["rule_id"], "event_ms"])
        sub = delisted_fills[
            (delisted_fills["event_ms"].isin(r_ev))
            & (delisted_fills["hold_h_cfg"] == int(rule["hold_h"]))
            & (delisted_fills["sl_pct_cfg"] == float(rule["sl_pct"]))
        ]
        delisted_audit.append({
            "rule_id": rule["rule_id"],
            "n_delisted29_coin_fills": len(sub),
            "n_delisted29_coins": int(sub["symbol"].nunique()) if len(sub) else 0,
            "delisted29_mean_short_ret_pct": round(float(sub["net_notional_bp"].mean() / 100.0), 3) if len(sub) else np.nan,
            "delisted29_win_pct": round(float((sub["net_notional_bp"] > 0).mean() * 100.0), 1) if len(sub) else np.nan,
        })

    full_summary = pd.concat([sum_632, sum_680], ignore_index=True)
    full_summary.to_csv(HERE / "phase2_summary_table.csv", index=False)

    out_json = {
        "experiment_id": CFG["experiment_id"],
        "elapsed_sec": round(time.time() - t0, 2),
        "locked_rules": rules_list,
        "executions_5m_core": len(fills_5m),
        "executions_680_1h_all": len(fills_680_1h),
        "parity_5m_vs_1h": parity_audit,
        "overlap_632_vs_680": overlap_audit,
        "delisted29_short_contribution": delisted_audit,
        "surge_control_balance": all_balance,
        "headline_main632_5m_oos": sum_632[sum_632["split"] == "OOS"].to_dict("records"),
        "headline_main632_5m_is": sum_632[sum_632["split"] == "IS"].to_dict("records"),
        "headline_all680_1h_full": sum_680[sum_680["split"] == "FULL"].to_dict("records"),
    }
    (HERE / "summary.json").write_text(json.dumps(out_json, indent=2, ensure_ascii=False))
    print(f"\n=== Phase 2B Complete in {time.time() - t0:.1f}s! ===", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
