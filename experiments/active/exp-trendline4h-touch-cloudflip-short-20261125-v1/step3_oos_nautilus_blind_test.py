"""Step 3 (VIRGIN SINGLE-SHOT OOS BLIND TEST):
Runs NautilusTrader 1.231.0 5m ONCE on sealed OOS (2025-07-01 ~ 2026-10-27) for the locked
E1_cloud_flip_exit arm across 1H & 15m signals + 1:2 random_ctrl + 1:2 cloudflip_ctrl,
then audits all 5 locked rules across IS / OOS / FULL with:
  1. Paired day-cluster & week-cluster Bootstrap 95% CI & p-values vs BOTH random_ctrl & cloudflip_ctrl.
  2. Real historical Binance funding settlement (covered subset) + 0/10/15bp slippage stress.
  3. Multi-slot strict-margin portfolio simulation (1.0% / 1.5% / 2.0% risk per trade, 6 slots, 3x lev)
     with exact 1H & 5m intrabar concurrent MTM drawdown audit against the 35% redline.

Run with:
  /Users/zhangzc/.local/bin/nautilus-python \
    experiments/active/exp-trendline4h-touch-cloudflip-short-20261125-v1/step3_oos_nautilus_blind_test.py
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SHARED = ROOT / "experiments/active/exp-trendline4h-fullmarket-20261124-shared"
sys.path.insert(0, str(SHARED))
sys.path.insert(0, str(HERE))

from nautilus_runner import (
    H1_MS,
    M5_MS,
    TAKER_FEE,
    run_nautilus_batch,
    summarize_paired_stats,
)

CFG = json.loads((HERE / "config.json").read_text())
LOCKED = json.loads((HERE / "locked_rules.json").read_text())
IS_START_MS = int(CFG["splits"]["is_start_ms"])
OOS_START_MS = int(CFG["splits"]["oos_start_ms"])
OOS_END_MS = int(CFG["splits"]["oos_end_ms"])


def apply_filter(df: pd.DataFrame, filter_id: str) -> pd.Series:
    if filter_id == "F0_all":
        return pd.Series(True, index=df.index)
    if filter_id == "F5_cohort_touch_ge3":
        return df["cohort_1h_touch_4h_n"].fillna(0) >= 3
    if filter_id == "F11_wait_ge_4h":
        return df["wait_h"].fillna(0.0) >= 4.0
    if filter_id == "F4_btc30d_le_15pct":
        return df["btc_trend_30d"].fillna(99.0) <= 0.15
    raise ValueError(f"Unknown filter_id: {filter_id}")


def compute_funding_audit(sig_df: pd.DataFrame) -> pd.DataFrame:
    """Attach exact Binance historical funding cost (positive = cost paid by short, negative = received)."""
    fund_cache: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    cov_flags: list[int] = []
    fund_bp_list: list[float] = []
    fund_r_list: list[float] = []

    for r in sig_df.itertuples(index=False):
        sym = str(r.symbol)
        if sym not in fund_cache:
            f_path = SHARED / "funding_index" / f"{sym}.npz"
            if f_path.exists():
                fz = np.load(f_path)
                fund_cache[sym] = (fz["times"].astype(np.int64), fz["rates"].astype(np.float64))
            else:
                fund_cache[sym] = (np.empty(0, dtype=np.int64), np.empty(0, dtype=np.float64))

        fts, frt = fund_cache[sym]
        e_ms, x_ms = int(r.entry_ms), int(r.exit_ms)
        if len(fts) == 0:
            cov_flags.append(0)
            fund_bp_list.append(float("nan"))
            fund_r_list.append(float("nan"))
            continue

        # Check coverage: funding timestamps exist bracketing [e_ms, x_ms] within +-12h
        i0 = int(np.searchsorted(fts, e_ms, side="right"))
        i1 = int(np.searchsorted(fts, x_ms, side="right"))
        # Require nearest known funding within 12h of entry and exit to call it covered
        has_start = (i0 > 0 and e_ms - fts[i0 - 1] <= 12 * H1_MS) or (i0 < len(fts) and fts[i0] - e_ms <= 12 * H1_MS)
        has_end = (i1 > 0 and x_ms - fts[i1 - 1] <= 12 * H1_MS) or (i1 < len(fts) and fts[i1] - x_ms <= 12 * H1_MS)
        if not (has_start and has_end):
            cov_flags.append(0)
            fund_bp_list.append(float("nan"))
            fund_r_list.append(float("nan"))
            continue

        # For a SHORT position: positive funding rate => short RECEIVES; negative => short PAYS
        # So cost_bp = -sum(rate) * 10000
        rates_in = frt[i0:i1]
        cost_frac = float(-np.sum(rates_in)) if len(rates_in) else 0.0
        cov_flags.append(1)
        fund_bp_list.append(cost_frac * 10000.0)
        rk_frac = float(r.risk) / float(r.entry)
        fund_r_list.append(cost_frac / max(rk_frac, 1e-6))

    out = sig_df.copy()
    out["fund_covered"] = cov_flags
    out["fund_cost_bp"] = fund_bp_list
    out["fund_cost_r"] = fund_r_list
    return out


def sim_portfolio_with_exact_5m_mtm(
    trades_df: pd.DataFrame,
    risk_pct_eq: float,
    slip_bp: float,
    max_slots: int = 6,
    leverage: float = 3.0,
    max_slot_notional_x: float = 0.75,
) -> dict[str, Any]:
    """Strict-margin multi-slot portfolio simulation + exact 5m concurrent intrabar MTM drawdown audit."""
    tdf = trades_df.sort_values(["entry_ms", "symbol"]).reset_index(drop=True)
    if tdf.empty:
        return {
            "taken": 0, "final_u": 1000.0, "cagr_pct": 0.0, "realized_dd_pct": 0.0,
            "mtm_5m_close_dd_pct": 0.0, "mtm_5m_worst_dd_pct": 0.0, "pass_dd_35": True,
            "worst_dd_utc": "", "max_conc": 0, "curve": [],
        }

    r_col = "net_r_0slip" if slip_bp == 0.0 else ("net_r_10slip" if slip_bp == 10.0 else "net_r_15slip")
    slip_frac = slip_bp / 10000.0

    cash_eq = 1000.0
    realized_peak = 1000.0
    realized_dd = 0.0
    open_pos: list[dict[str, Any]] = []
    taken_records: list[dict[str, Any]] = []
    max_conc = 0

    for row in tdf.itertuples(index=False):
        e_ms = int(row.entry_ms)
        x_ms = int(row.exit_ms)
        sym = str(row.symbol)

        # Close positions exited at or before e_ms
        still_open: list[dict[str, Any]] = []
        closing_now = [p for p in open_pos if p["exit_ms"] <= e_ms]
        closing_now.sort(key=lambda p: p["exit_ms"])
        for p in closing_now:
            cash_eq += p["pnl_u"]
            realized_peak = max(realized_peak, cash_eq)
            if realized_peak > 0:
                realized_dd = max(realized_dd, (realized_peak - cash_eq) / realized_peak * 100.0)
        for p in open_pos:
            if p["exit_ms"] > e_ms:
                still_open.append(p)
        open_pos = still_open

        if len(open_pos) >= max_slots:
            continue
        if any(p["symbol"] == sym for p in open_pos):
            continue
        if cash_eq <= 10.0:
            continue

        used_margin = sum(p["margin_u"] for p in open_pos)
        free_eq = cash_eq - used_margin
        if free_eq <= 10.0:
            continue

        ep = float(row.entry)
        rk_frac = float(row.risk) / ep
        # Target risk in USDT = cash_eq * risk_pct_eq
        notional_u = min(cash_eq * risk_pct_eq / max(rk_frac, 1e-6), cash_eq * max_slot_notional_x)
        margin_u = notional_u / leverage
        if margin_u > free_eq:
            margin_u = free_eq
            notional_u = margin_u * leverage
        if notional_u < 10.0:
            continue

        r_val = float(getattr(row, r_col))
        risk_u = notional_u * rk_frac
        pnl_u = risk_u * r_val

        rec = {
            "symbol": sym,
            "entry_ms": e_ms,
            "exit_ms": x_ms,
            "entry_px": ep,
            "stop_px": float(row.stop),
            "notional_u": notional_u,
            "margin_u": margin_u,
            "pnl_u": pnl_u,
            "net_r": r_val,
        }
        open_pos.append(rec)
        taken_records.append(rec)
        max_conc = max(max_conc, len(open_pos))

    # Close remaining open positions
    open_pos.sort(key=lambda p: p["exit_ms"])
    for p in open_pos:
        cash_eq += p["pnl_u"]
        realized_peak = max(realized_peak, cash_eq)
        if realized_peak > 0:
            realized_dd = max(realized_dd, (realized_peak - cash_eq) / realized_peak * 100.0)

    # Exact 5m concurrent intrabar MTM audit across all taken trades
    if not taken_records:
        return {
            "taken": 0, "final_u": 1000.0, "cagr_pct": 0.0, "realized_dd_pct": 0.0,
            "mtm_5m_close_dd_pct": 0.0, "mtm_5m_worst_dd_pct": 0.0, "pass_dd_35": True,
            "worst_dd_utc": "", "max_conc": 0, "curve": [],
        }

    # Build sparse 5m timeline covering only active trade intervals (fast & exact!)
    # Collect realized cash delta and active unreal delta on exact 5m grid of all active intervals
    # Group taken_records by symbol to load each npz only once
    sym_to_recs: dict[str, list[dict[str, Any]]] = {}
    for rec in taken_records:
        sym_to_recs.setdefault(rec["symbol"], []).append(rec)

    # Active 5m timestamps union across all taken trades
    close_unreal_by_ts: dict[int, float] = {}
    worst_unreal_by_ts: dict[int, float] = {}
    realized_delta_by_ts: dict[int, float] = {}
    for rec in taken_records:
        realized_delta_by_ts[rec["exit_ms"]] = realized_delta_by_ts.get(rec["exit_ms"], 0.0) + rec["pnl_u"]

    fee_in = TAKER_FEE + slip_frac
    fee_out = TAKER_FEE + slip_frac

    for sym, recs in sym_to_recs.items():
        z5 = np.load(SHARED / "data_5m" / f"{sym}.npz")
        cm5 = z5["ts"].astype(np.int64) + M5_MS
        h5 = z5["high"].astype(np.float64)
        c5 = z5["close"].astype(np.float64)
        for rec in recs:
            e_ms, x_ms = rec["entry_ms"], rec["exit_ms"]
            ep, sp, not_u = rec["entry_px"], rec["stop_px"], rec["notional_u"]
            i0 = int(np.searchsorted(cm5, e_ms, side="right"))
            i1 = int(np.searchsorted(cm5, x_ms, side="left"))  # strictly before exit_ms (at exit_ms realized kicks in)
            if i1 > i0:
                t_seg = cm5[i0:i1]
                h_seg = np.minimum(h5[i0:i1], sp)
                c_seg = np.minimum(c5[i0:i1], sp)
                u_c = not_u * ((ep - c_seg) / ep - fee_in - fee_out * (c_seg / ep))
                u_w = not_u * ((ep - h_seg) / ep - fee_in - fee_out * (h_seg / ep))
                for t_val, vc, vw in zip(t_seg, u_c, u_w):
                    ti = int(t_val)
                    close_unreal_by_ts[ti] = close_unreal_by_ts.get(ti, 0.0) + float(vc)
                    worst_unreal_by_ts[ti] = worst_unreal_by_ts.get(ti, 0.0) + float(vw)
            # Also include intrabar worst on exact exit_ms bar (relative to already-realized pnl_u)
            ix = int(np.searchsorted(cm5, x_ms, side="left"))
            if ix < len(cm5) and int(cm5[ix]) == x_ms:
                hx = min(float(h5[ix]), sp)
                u_wx = not_u * ((ep - hx) / ep - fee_in - fee_out * (hx / ep))
                extra_w = min(0.0, u_wx - rec["pnl_u"])
                if extra_w < 0.0:
                    worst_unreal_by_ts[x_ms] = worst_unreal_by_ts.get(x_ms, 0.0) + extra_w

    all_ts = sorted(set(close_unreal_by_ts.keys()) | set(worst_unreal_by_ts.keys()) | set(realized_delta_by_ts.keys()))
    cur_realized = 1000.0
    pk_c = 1000.0
    pk_w = 1000.0
    dd_c = 0.0
    dd_w = 0.0
    worst_ms = all_ts[0]

    for ti in all_ts:
        cur_realized += realized_delta_by_ts.get(ti, 0.0)
        eq_c = cur_realized + close_unreal_by_ts.get(ti, 0.0)
        eq_w = cur_realized + worst_unreal_by_ts.get(ti, 0.0)
        # Intrabar worst evaluated against prior peak (no bar-internal peak lookahead)
        if pk_w > 0:
            dw = (pk_w - eq_w) / pk_w * 100.0
            if dw > dd_w:
                dd_w = dw
                worst_ms = ti
        pk_c = max(pk_c, eq_c)
        pk_w = max(pk_w, eq_c)
        if pk_c > 0:
            dc = (pk_c - eq_c) / pk_c * 100.0
            dd_c = max(dd_c, dc)

    # Compact realized equity curve at each trade close for plotting
    curve_pts: list[dict[str, Any]] = [{"ts_ms": int(taken_records[0]["entry_ms"]), "eq_u": 1000.0}]
    eq_run = 1000.0
    for rec in sorted(taken_records, key=lambda x: x["exit_ms"]):
        eq_run += rec["pnl_u"]
        curve_pts.append({"ts_ms": int(rec["exit_ms"]), "eq_u": round(eq_run, 2)})

    span_yr = max((all_ts[-1] - all_ts[0]) / (365.25 * 24 * H1_MS), 0.25)
    cagr = ((max(cash_eq, 1.0) / 1000.0) ** (1.0 / span_yr) - 1.0) * 100.0

    return {
        "taken": len(taken_records),
        "final_u": round(cash_eq, 2),
        "cagr_pct": round(cagr, 1),
        "realized_dd_pct": round(realized_dd, 2),
        "mtm_5m_close_dd_pct": round(dd_c, 2),
        "mtm_5m_worst_dd_pct": round(dd_w, 2),
        "pass_dd_35": bool(dd_w <= 35.0),
        "worst_dd_utc": pd.to_datetime(worst_ms, unit="ms", utc=True).strftime("%Y-%m-%d %H:%M UTC"),
        "max_conc": max_conc,
        "curve": curve_pts,
    }


def main() -> None:
    t0 = time.time()
    sigs_all = pd.read_parquet(HERE / "candidates_signals.parquet")
    ctrls_all = pd.read_parquet(HERE / "candidates_controls.parquet")

    # 1. SINGLE-SHOT VIRGIN SEALED OOS NAUTILUS 5m EXECUTION (E1_cloud_flip_exit ONLY)
    sigs_oos = sigs_all[sigs_all["split"] == "OOS"].copy()
    ctrls_oos = ctrls_all[ctrls_all["split"] == "OOS"].copy()
    assert int(sigs_oos["entry_ms"].min()) >= OOS_START_MS, "IS leaked into OOS signals!"
    assert int(sigs_oos["entry_ms"].max()) < OOS_END_MS, "Post-OOS leaked into OOS signals!"

    e_sig = sigs_oos[["signal_id", "tf", "symbol", "split", "entry_ms", "stop_px"]].copy()
    e_sig["trade_id"] = e_sig["signal_id"]
    e_sig["matched_signal_id"] = e_sig["signal_id"]
    e_sig["kind"] = "signal"
    e_ctrl = ctrls_oos[["ctrl_id", "matched_signal_id", "kind", "tf", "symbol", "split", "entry_ms", "stop_px"]].rename(
        columns={"ctrl_id": "trade_id"},
    )
    entries_oos = pd.concat([
        e_sig[["trade_id", "matched_signal_id", "kind", "tf", "symbol", "split", "entry_ms", "stop_px"]],
        e_ctrl[["trade_id", "matched_signal_id", "kind", "tf", "symbol", "split", "entry_ms", "stop_px"]],
    ], ignore_index=True)

    oos_cache = HERE / "oos_nautilus_results.parquet"
    if oos_cache.exists():
        print(f"Reusing already completed single-shot OOS Nautilus results: {oos_cache.name}")
        res_oos = pd.read_parquet(oos_cache)
    else:
        print(f"Running VIRGIN SINGLE-SHOT OOS NautilusTrader 1.231.0 5m ({len(entries_oos)} entries, E1_cloud_flip_exit)...")
        res_oos = run_nautilus_batch(entries_oos, [("E1_cloud_flip_exit", "OHLC")], hard_end_ms=OOS_END_MS, max_workers=8)
        res_oos.to_parquet(oos_cache, index=False)

    # Combine IS (E1 only) + OOS (E1 only) for unified reporting
    res_is = pd.read_parquet(HERE / "is_nautilus_results.parquet")
    res_is_e1 = res_is[res_is["arm"] == "E1_cloud_flip_exit"].copy()
    res_all = pd.concat([res_is_e1, res_oos], ignore_index=True)

    # Attach funding audit to all signal trades
    drop_overlap = [c for c in ["symbol", "tf", "split", "entry_ms", "stop_px", "risk", "entry_px", "entry_i5"] if c in sigs_all.columns]
    sig_feats = sigs_all.drop(columns=drop_overlap)
    sig_trades_all = res_all[res_all["kind"] == "signal"].merge(
        sig_feats, left_on="trade_id", right_on="signal_id", how="left",
    )
    sig_trades_all = compute_funding_audit(sig_trades_all)
    sig_trades_all.to_parquet(HERE / "all_signal_trades_with_funding.parquet", index=False)

    ctrl_rand_all = res_all[res_all["kind"] == "random_ctrl"].copy()
    ctrl_cflip_all = res_all[res_all["kind"] == "cloudflip_ctrl"].copy()

    # 2. Evaluate all 5 locked rules across IS / OOS / FULL
    ind_rows: list[dict[str, Any]] = []
    port_rows: list[dict[str, Any]] = []
    yearly_rows: list[dict[str, Any]] = []
    curves_dump: dict[str, Any] = {}

    for rule in LOCKED["rules"]:
        rid = str(rule["rule_id"])
        tf_name = str(rule["tf"])
        fid = str(rule["filter_id"])

        s_tf = sig_trades_all[sig_trades_all["tf"] == tf_name].copy()
        s_rule = s_tf[apply_filter(s_tf, fid)].copy()
        kept_ids = set(s_rule["trade_id"])
        r_rule = ctrl_rand_all[(ctrl_rand_all["tf"] == tf_name) & (ctrl_rand_all["matched_signal_id"].isin(kept_ids))]
        c_rule = ctrl_cflip_all[(ctrl_cflip_all["tf"] == tf_name) & (ctrl_cflip_all["matched_signal_id"].isin(kept_ids))]

        for sp in ("IS", "OOS", "FULL"):
            sm = s_rule if sp == "FULL" else s_rule[s_rule["split"] == sp]
            rm = r_rule if sp == "FULL" else r_rule[r_rule["split"] == sp]
            cm = c_rule if sp == "FULL" else c_rule[c_rule["split"] == sp]

            st0 = summarize_paired_stats(sm, rm, "net_r_0slip", seed=101)
            st10 = summarize_paired_stats(sm, rm, "net_r_10slip", seed=102)
            st15 = summarize_paired_stats(sm, rm, "net_r_15slip", seed=103)
            stc = summarize_paired_stats(sm, cm, "net_r_0slip", seed=104)

            cov_f = sm[sm["fund_covered"] == 1]
            f_cov_pct = round(len(cov_f) / max(len(sm), 1) * 100.0, 1)
            f_mean_bp = round(float(cov_f["fund_cost_bp"].mean()), 2) if len(cov_f) else float("nan")
            f_p95_bp = round(float(np.percentile(cov_f["fund_cost_bp"], 95)), 2) if len(cov_f) else float("nan")
            f_mean_r = round(float(cov_f["fund_cost_r"].mean()), 4) if len(cov_f) else float("nan")

            ind_rows.append({
                "rule_id": rid,
                "tf": tf_name,
                "split": sp,
                "n_sig": st0["n_sig"],
                "n_days": st0.get("n_days", 0),
                "n_weeks": st0.get("n_weeks", 0),
                "win_pct": st0.get("win_pct", 0.0),
                "avg_win_r": st0.get("avg_win_r", 0.0),
                "avg_loss_r": st0.get("avg_loss_r", 0.0),
                "payoff_r": st0.get("payoff_r", 0.0),
                "pf": st0.get("pf", 0.0),
                "mean_r_0slip": st0.get("mean_r", 0.0),
                "mean_r_10slip": st10.get("mean_r", 0.0),
                "mean_r_15slip": st15.get("mean_r", 0.0),
                "sum_r_0slip": st0.get("sum_r", 0.0),
                "mean_pct_0slip": st0.get("mean_pct", 0.0),
                "vs_rand_ex_r": st0.get("excess_r", float("nan")),
                "vs_rand_day_eq": st0.get("day_eq_excess_r", float("nan")),
                "vs_rand_day_p": st0.get("day_p", float("nan")),
                "vs_rand_wk_ci95": st0.get("wk_ci95", ""),
                "vs_rand_wk_p": st0.get("wk_p", float("nan")),
                "vs_cflip_ex_r": stc.get("excess_r", float("nan")),
                "vs_cflip_wk_ci95": stc.get("wk_ci95", ""),
                "vs_cflip_wk_p": stc.get("wk_p", float("nan")),
                "mean_hold_h": st0.get("mean_hold_h", 0.0),
                "fund_cov_pct": f_cov_pct,
                "fund_mean_cost_bp": f_mean_bp,
                "fund_p95_cost_bp": f_p95_bp,
                "fund_mean_cost_r": f_mean_r,
            })

            # Portfolio + exact 5m MTM for 1H rules (1.0% / 1.5% / 2.0% risk per trade, 0 & 10bp slip)
            if tf_name == "1h" or rid == "S4_15m_base":
                for risk_eq in (0.010, 0.015, 0.020):
                    for slip_bp in (0.0, 10.0):
                        pm = sim_portfolio_with_exact_5m_mtm(sm, risk_pct_eq=risk_eq, slip_bp=slip_bp)
                        port_rows.append({
                            "rule_id": rid,
                            "split": sp,
                            "risk_pct": f"{risk_eq * 100:.1f}%",
                            "slip_bp": slip_bp,
                            "taken": pm["taken"],
                            "max_conc": pm["max_conc"],
                            "final_u": pm["final_u"],
                            "cagr_pct": pm["cagr_pct"],
                            "realized_dd_pct": pm["realized_dd_pct"],
                            "mtm_5m_close_dd_pct": pm["mtm_5m_close_dd_pct"],
                            "mtm_5m_worst_dd_pct": pm["mtm_5m_worst_dd_pct"],
                            "pass_dd_35": pm["pass_dd_35"],
                            "worst_dd_utc": pm["worst_dd_utc"],
                        })
                        if sp == "FULL" and risk_eq == 0.015:
                            curves_dump[f"{rid}_r15_s{int(slip_bp)}"] = {
                                "rule_id": rid,
                                "label_zh": rule["label_zh"],
                                "slip_bp": slip_bp,
                                "final_u": pm["final_u"],
                                "mtm_5m_worst_dd_pct": pm["mtm_5m_worst_dd_pct"],
                                "curve": pm["curve"],
                            }

        # Yearly attribution
        sy = s_rule.copy()
        sy["year"] = pd.to_datetime(sy["entry_ms"], unit="ms", utc=True).dt.year
        for yr, grp in sy.groupby("year"):
            r0 = grp["net_r_0slip"].to_numpy(float)
            r10 = grp["net_r_10slip"].to_numpy(float)
            yearly_rows.append({
                "rule_id": rid,
                "year": int(yr),
                "n_sig": len(grp),
                "win_pct": round(float((r0 > 0).mean() * 100.0), 1),
                "mean_r_0slip": round(float(r0.mean()), 3),
                "mean_r_10slip": round(float(r10.mean()), 3),
                "sum_r_0slip": round(float(r0.sum()), 2),
                "sum_r_10slip": round(float(r10.sum()), 2),
                "mean_pct_0slip": round(float(grp["net_pct_0slip"].mean()), 2),
            })

    ind_df = pd.DataFrame(ind_rows)
    port_df = pd.DataFrame(port_rows)
    yr_df = pd.DataFrame(yearly_rows)
    ind_df.to_csv(HERE / "oos_blind_independent_summary.csv", index=False)
    port_df.to_csv(HERE / "oos_blind_portfolio_mtm_audit.csv", index=False)
    yr_df.to_csv(HERE / "yearly_attribution.csv", index=False)
    (HERE / "portfolio_curves_r15.json").write_text(json.dumps(curves_dump, indent=2, ensure_ascii=False))

    summary_json = {
        "experiment_id": CFG["experiment_id"],
        "virgin_oos_blind_test": True,
        "elapsed_sec": round(time.time() - t0, 2),
        "independent_summary": ind_rows,
        "portfolio_mtm_audit": port_rows,
    }
    (HERE / "summary.json").write_text(json.dumps(summary_json, indent=2, ensure_ascii=False))

    print("\n=== VIRGIN SEALED OOS & FULL INDEPENDENT SUMMARY (E1_cloud_flip_exit) ===")
    cols_show = [
        "rule_id", "split", "n_sig", "win_pct", "payoff_r", "pf",
        "mean_r_0slip", "mean_r_10slip", "sum_r_0slip",
        "vs_rand_ex_r", "vs_rand_wk_p", "vs_cflip_ex_r", "vs_cflip_wk_p", "fund_mean_cost_bp",
    ]
    print(ind_df[cols_show].to_string(index=False))

    print("\n=== PORTFOLIO & EXACT 5m MTM AUDIT (risk=1.5% & 1.0%, 0bp & 10bp slip) ===")
    p_show = port_df[port_df["risk_pct"].isin(["1.0%", "1.5%"])][[
        "rule_id", "split", "risk_pct", "slip_bp", "taken", "final_u", "cagr_pct", "mtm_5m_worst_dd_pct", "pass_dd_35",
    ]]
    print(p_show.to_string(index=False))

    print("\n=== YEARLY ATTRIBUTION (S0_1h_base & S1_1h_cohort_ge3) ===")
    print(yr_df[yr_df["rule_id"].isin(["S0_1h_base", "S1_1h_cohort_ge3"])].to_string(index=False))
    print(f"\nCompleted VIRGIN OOS blind test in {summary_json['elapsed_sec']}s.")


if __name__ == "__main__":
    main()
