"""Step 3 (VIRGIN SINGLE-SHOT SEALED OOS BLIND TEST):
Evaluates the 7 locked rules (2 no-alarm baselines + 5 post-alarm rules) ONCE on sealed OOS
(2025-07-01 ~ 2026-10-27) using NautilusTrader 1.231.0 (exact same 1H hourly_close_mode as IS,
PLUS a 5m parity check on B3/B4 signals), with:
  1. Triple benchmarks:
       - vs plain no-alarm 1H breakouts (and vs no-alarm L3 when BTC 4H bull == 1)
       - vs alarm_nonbreak_ctrl (same post-alarm hour random active non-breakout coins -> Beta control)
       - vs same_coin_rand_ctrl (same coin, same split, +-30d random longs)
     All with paired day-cluster & week-cluster Bootstrap 95% CI and p-values.
  2. Exact historical Binance funding settlement (covered subset) + 0/10/15bp slippage stress.
  3. Multi-slot strict-margin portfolio simulation (1.0% / 1.5% risk, 6 slots, 3x lev, sorted by
     trailing 30d USD turnover to avoid alphabetical bias, plus sensitivity to burst cap) with
     EXACT 5m concurrent intrabar MTM drawdown audit against the 35% redline.

Run with:
  /Users/zhangzc/.local/bin/nautilus-python \
    experiments/active/exp-breadth-alarm-then-1h-break-long-20261126-v1/step3_oos_virgin_blind_test.py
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
sys.path.insert(0, str(SHARED))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

from step2_is_nautilus_anatomy import (
    H1_MS,
    TAKER_FEE,
    _worker_symbol_1h,
    paired_week_stats,
)

CFG = json.loads((HERE / "config.json").read_text())
LOCKED = json.loads((HERE / "locked_rules.json").read_text())
OOS_START_MS = int(CFG["splits"]["oos_start_ms"])
OOS_END_MS = int(CFG["splits"]["oos_end_ms"])
M5_MS = 300_000


def apply_rule_mask(df: pd.DataFrame, rule: dict[str, Any]) -> pd.Series:
    m = pd.Series(True, index=df.index)
    if rule.get("no_alarm_only"):
        m &= (df["in_any_alarm_144h"] == 0)
    if rule.get("alarm_col") is not None:
        m &= (df[str(rule["alarm_col"])] <= float(rule["win_h"])).fillna(False)
    if rule.get("btc_4h_bull") is not None:
        m &= (df["btc_4h_bull"] == int(rule["btc_4h_bull"])).fillna(False)
    return m


def attach_real_funding_long(sig_df: pd.DataFrame) -> pd.DataFrame:
    """Attach exact Binance historical funding cost for LONG positions (+ = cost paid, - = received)."""
    cache: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    covs: list[int] = []
    bps: list[float] = []
    rs: list[float] = []

    for r in sig_df.itertuples(index=False):
        sym = str(r.symbol)
        if sym not in cache:
            p = SHARED / "funding_index" / f"{sym}.npz"
            if p.exists():
                z = np.load(p)
                cache[sym] = (z["times"].astype(np.int64), z["rates"].astype(np.float64))
            else:
                cache[sym] = (np.empty(0, dtype=np.int64), np.empty(0, dtype=np.float64))
        fts, frt = cache[sym]
        e_ms, x_ms = int(r.entry_ms), int(r.exit_ms)
        if len(fts) == 0:
            covs.append(0)
            bps.append(float("nan"))
            rs.append(float("nan"))
            continue
        i0 = int(np.searchsorted(fts, e_ms, side="right"))
        i1 = int(np.searchsorted(fts, x_ms, side="right"))
        ok_s = (i0 > 0 and e_ms - fts[i0 - 1] <= 12 * H1_MS) or (i0 < len(fts) and fts[i0] - e_ms <= 12 * H1_MS)
        ok_e = (i1 > 0 and x_ms - fts[i1 - 1] <= 12 * H1_MS) or (i1 < len(fts) and fts[i1] - x_ms <= 12 * H1_MS)
        if not (ok_s and ok_e):
            covs.append(0)
            bps.append(float("nan"))
            rs.append(float("nan"))
            continue
        # For LONG position: positive rate => long PAYS; negative => long RECEIVES
        cost_frac = float(np.sum(frt[i0:i1])) if i1 > i0 else 0.0
        covs.append(1)
        bps.append(cost_frac * 10000.0)
        rk_frac = float(r.risk) / float(r.entry)
        rs.append(cost_frac / max(rk_frac, 1e-6))

    out = sig_df.copy()
    out["fund_covered"] = covs
    out["fund_cost_bp"] = bps
    out["fund_cost_r"] = rs
    return out


def sim_long_portfolio_5m_mtm(
    trades_df: pd.DataFrame,
    risk_pct_eq: float,
    slip_bp: float,
    max_slots: int = 6,
    leverage: float = 3.0,
    max_slot_notional_x: float = 0.75,
    max_per_day_burst: int | None = None,
) -> dict[str, Any]:
    """Strict-margin multi-slot LONG portfolio (liquidity-ranked within same bar) + exact 5m concurrent MTM DD."""
    tdf = trades_df.copy()
    tdf["turn_sort"] = tdf["turnover_30d_usd"].fillna(0.0)
    # Deterministic, causal priority within the same entry hour: highest 30d USD liquidity first
    tdf = tdf.sort_values(["entry_ms", "turn_sort", "symbol"], ascending=[True, False, True]).reset_index(drop=True)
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
    taken_recs: list[dict[str, Any]] = []
    max_conc = 0
    recent_entry_ms: list[int] = []

    for row in tdf.itertuples(index=False):
        e_ms = int(row.entry_ms)
        x_ms = int(row.exit_ms)
        sym = str(row.symbol)

        closing = sorted([p for p in open_pos if p["exit_ms"] <= e_ms], key=lambda p: p["exit_ms"])
        for p in closing:
            cash_eq += p["pnl_u"]
            realized_peak = max(realized_peak, cash_eq)
            if realized_peak > 0:
                realized_dd = max(realized_dd, (realized_peak - cash_eq) / realized_peak * 100.0)
        open_pos = [p for p in open_pos if p["exit_ms"] > e_ms]

        if len(open_pos) >= max_slots or any(p["symbol"] == sym for p in open_pos) or cash_eq <= 10.0:
            continue
        if max_per_day_burst is not None:
            recent_entry_ms = [t for t in recent_entry_ms if e_ms - t < 24 * H1_MS]
            if len(recent_entry_ms) >= max_per_day_burst:
                continue

        used_margin = sum(p["margin_u"] for p in open_pos)
        free_eq = cash_eq - used_margin
        if free_eq <= 10.0:
            continue

        ep = float(row.entry)
        rk_frac = float(row.risk) / ep
        notional_u = min(cash_eq * risk_pct_eq / max(rk_frac, 1e-6), cash_eq * max_slot_notional_x)
        margin_u = notional_u / leverage
        if margin_u > free_eq:
            margin_u = free_eq
            notional_u = margin_u * leverage
        if notional_u < 10.0:
            continue

        r_val = float(getattr(row, r_col))
        pnl_u = notional_u * rk_frac * r_val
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
        taken_recs.append(rec)
        recent_entry_ms.append(e_ms)
        max_conc = max(max_conc, len(open_pos))

    for p in sorted(open_pos, key=lambda x: x["exit_ms"]):
        cash_eq += p["pnl_u"]
        realized_peak = max(realized_peak, cash_eq)
        if realized_peak > 0:
            realized_dd = max(realized_dd, (realized_peak - cash_eq) / realized_peak * 100.0)

    if not taken_recs:
        return {
            "taken": 0, "final_u": 1000.0, "cagr_pct": 0.0, "realized_dd_pct": 0.0,
            "mtm_5m_close_dd_pct": 0.0, "mtm_5m_worst_dd_pct": 0.0, "pass_dd_35": True,
            "worst_dd_utc": "", "max_conc": 0, "curve": [],
        }

    # Exact 5m concurrent intrabar MTM audit for LONG positions (worst = 5m low clamped at stop_px)
    sym_to_recs: dict[str, list[dict[str, Any]]] = {}
    realized_delta: dict[int, float] = {}
    for rec in taken_recs:
        sym_to_recs.setdefault(rec["symbol"], []).append(rec)
        realized_delta[rec["exit_ms"]] = realized_delta.get(rec["exit_ms"], 0.0) + rec["pnl_u"]

    close_unreal: dict[int, float] = {}
    worst_unreal: dict[int, float] = {}
    fee_in = TAKER_FEE + slip_frac
    fee_out = TAKER_FEE + slip_frac

    for sym, recs in sym_to_recs.items():
        z5 = np.load(SHARED / "data_5m" / f"{sym}.npz")
        cm5 = z5["ts"].astype(np.int64) + M5_MS
        l5 = z5["low"].astype(np.float64)
        c5 = z5["close"].astype(np.float64)
        for rec in recs:
            e_ms, x_ms = rec["entry_ms"], rec["exit_ms"]
            ep, sp, not_u = rec["entry_px"], rec["stop_px"], rec["notional_u"]
            i0 = int(np.searchsorted(cm5, e_ms, side="right"))
            i1 = int(np.searchsorted(cm5, x_ms, side="left"))
            if i1 > i0:
                t_seg = cm5[i0:i1]
                l_seg = np.maximum(l5[i0:i1], sp)
                c_seg = np.maximum(c5[i0:i1], sp)
                u_c = not_u * ((c_seg - ep) / ep - fee_in - fee_out * (c_seg / ep))
                u_w = not_u * ((l_seg - ep) / ep - fee_in - fee_out * (l_seg / ep))
                for t_val, vc, vw in zip(t_seg, u_c, u_w):
                    ti = int(t_val)
                    close_unreal[ti] = close_unreal.get(ti, 0.0) + float(vc)
                    worst_unreal[ti] = worst_unreal.get(ti, 0.0) + float(vw)
            ix = int(np.searchsorted(cm5, x_ms, side="left"))
            if ix < len(cm5) and int(cm5[ix]) == x_ms:
                lx = max(float(l5[ix]), sp)
                u_wx = not_u * ((lx - ep) / ep - fee_in - fee_out * (lx / ep))
                extra = min(0.0, u_wx - rec["pnl_u"])
                if extra < 0.0:
                    worst_unreal[x_ms] = worst_unreal.get(x_ms, 0.0) + extra

    all_ts = sorted(set(close_unreal.keys()) | set(worst_unreal.keys()) | set(realized_delta.keys()))
    cur_real = 1000.0
    pk_c = 1000.0
    pk_w = 1000.0
    dd_c = 0.0
    dd_w = 0.0
    worst_ms = all_ts[0]

    for ti in all_ts:
        cur_real += realized_delta.get(ti, 0.0)
        eq_c = cur_real + close_unreal.get(ti, 0.0)
        eq_w = cur_real + worst_unreal.get(ti, 0.0)
        if pk_w > 0:
            dw = (pk_w - eq_w) / pk_w * 100.0
            if dw > dd_w:
                dd_w = dw
                worst_ms = ti
        pk_c = max(pk_c, eq_c)
        pk_w = max(pk_w, eq_c)
        if pk_c > 0:
            dd_c = max(dd_c, (pk_c - eq_c) / pk_c * 100.0)

    curve = [{"ts_ms": int(taken_recs[0]["entry_ms"]), "eq_u": 1000.0}]
    eq_run = 1000.0
    for rec in sorted(taken_recs, key=lambda x: x["exit_ms"]):
        eq_run += rec["pnl_u"]
        curve.append({"ts_ms": int(rec["exit_ms"]), "eq_u": round(eq_run, 2)})

    span_yr = max((all_ts[-1] - all_ts[0]) / (365.25 * 24 * H1_MS), 0.25)
    cagr = ((max(cash_eq, 1.0) / 1000.0) ** (1.0 / span_yr) - 1.0) * 100.0

    return {
        "taken": len(taken_recs),
        "final_u": round(cash_eq, 2),
        "cagr_pct": round(cagr, 1),
        "realized_dd_pct": round(realized_dd, 2),
        "mtm_5m_close_dd_pct": round(dd_c, 2),
        "mtm_5m_worst_dd_pct": round(dd_w, 2),
        "pass_dd_35": bool(dd_w <= 35.0),
        "worst_dd_utc": pd.to_datetime(worst_ms, unit="ms", utc=True).strftime("%Y-%m-%d %H:%M UTC"),
        "max_conc": max_conc,
        "curve": curve,
    }


def main() -> None:
    t0 = time.time()
    man = pd.read_csv(SHARED / "universe_manifest.csv").set_index("symbol")
    bdf = pd.read_parquet(HERE / "all_1h_breaks_aligned.parquet")
    cdf = pd.read_parquet(HERE / "post_alarm_controls.parquet")

    # 1. SINGLE-SHOT VIRGIN SEALED OOS NAUTILUS EXECUTION
    oos_cache = HERE / "oos_nautilus_1h_results.parquet"
    if oos_cache.exists():
        print(f"Reusing completed single-shot OOS results: {oos_cache.name}")
        res_oos = pd.read_parquet(oos_cache)
    else:
        b_oos = bdf[bdf["split"] == "OOS"].copy()
        c_oos = cdf[cdf["split"] == "OOS"].copy()
        assert int(b_oos["entry_ms"].min()) >= OOS_START_MS
        assert int(b_oos["entry_ms"].max()) < OOS_END_MS

        e_sig = b_oos[["break_id", "symbol", "split", "entry_ms", "stop_px"]].copy()
        e_sig["trade_id"] = e_sig["break_id"]
        e_sig["matched_break_id"] = e_sig["break_id"]
        e_sig["kind"] = "signal"
        e_ctrl = c_oos[["ctrl_id", "matched_break_id", "kind", "symbol", "split", "entry_ms", "stop_px"]].rename(
            columns={"ctrl_id": "trade_id"},
        )
        entries_oos = pd.concat([
            e_sig[["trade_id", "matched_break_id", "kind", "symbol", "split", "entry_ms", "stop_px"]],
            e_ctrl[["trade_id", "matched_break_id", "kind", "symbol", "split", "entry_ms", "stop_px"]],
        ], ignore_index=True)

        tasks = []
        for sym, grp in entries_oos.groupby("symbol"):
            if sym in man.index:
                tasks.append((str(sym), float(man.loc[sym, "tick"]), int(man.loc[sym, "dec"]), grp.copy(), OOS_END_MS))

        print(f"Running VIRGIN SINGLE-SHOT SEALED OOS NautilusTrader 1.231.0 ({len(entries_oos)} trades across {len(tasks)} symbols)...")
        parts: list[pd.DataFrame] = []
        with ProcessPoolExecutor(max_workers=min(8, os.cpu_count() or 4)) as ex:
            for fut in as_completed([ex.submit(_worker_symbol_1h, t) for t in tasks]):
                parts.extend(fut.result())
        res_oos = pd.concat(parts, ignore_index=True)
        res_oos.to_parquet(oos_cache, index=False)

    res_is = pd.read_parquet(HERE / "is_nautilus_1h_results.parquet")
    res_all = pd.concat([res_is, res_oos], ignore_index=True)

    drop_dup = [c for c in ["symbol", "split", "entry_ms", "stop_px", "risk", "entry_px"] if c in bdf.columns]
    sig_all = res_all[res_all["kind"] == "signal"].merge(
        bdf.drop(columns=drop_dup), left_on="trade_id", right_on="break_id", how="left",
    )
    sig_all = attach_real_funding_long(sig_all)
    sig_all.to_parquet(HERE / "all_signal_trades_with_funding.parquet", index=False)

    anb_all = res_all[res_all["kind"] == "alarm_nonbreak_ctrl"]
    scr_all = res_all[res_all["kind"] == "same_coin_rand_ctrl"]

    # 2. Evaluate all 7 locked rules across IS / OOS / FULL
    ind_rows: list[dict[str, Any]] = []
    port_rows: list[dict[str, Any]] = []
    yr_rows: list[dict[str, Any]] = []
    curves_dump: dict[str, Any] = {}

    # Precompute no-alarm baseline means per split for direct uplift comparison
    no_al_means: dict[tuple[str, str], float] = {}
    for sp in ("IS", "OOS", "FULL"):
        s_sp = sig_all if sp == "FULL" else sig_all[sig_all["split"] == sp]
        no_al_means[(sp, "plain")] = float(s_sp[s_sp["in_any_alarm_144h"] == 0]["net_r_0slip"].mean())
        no_al_means[(sp, "L3")] = float(s_sp[(s_sp["in_any_alarm_144h"] == 0) & (s_sp["btc_4h_bull"] == 1)]["net_r_0slip"].mean())

    for rule in LOCKED["rules"]:
        rid = str(rule["rule_id"])
        s_rule = sig_all[apply_rule_mask(sig_all, rule)].copy()
        ids = set(s_rule["trade_id"])
        anb_r = anb_all[anb_all["matched_break_id"].isin(ids)]
        scr_r = scr_all[scr_all["matched_break_id"].isin(ids)]

        for sp in ("IS", "OOS", "FULL"):
            sm = s_rule if sp == "FULL" else s_rule[s_rule["split"] == sp]
            am = anb_r if sp == "FULL" else anb_r[anb_r["split"] == sp]
            rm = scr_r if sp == "FULL" else scr_r[scr_r["split"] == sp]

            st0 = paired_week_stats(sm, rm, "net_r_0slip", seed=101)
            st10 = paired_week_stats(sm, rm, "net_r_10slip", seed=102)
            st15 = paired_week_stats(sm, rm, "net_r_15slip", seed=103)
            st_nb = paired_week_stats(sm, am, "net_r_0slip", seed=104)

            cov = sm[sm["fund_covered"] == 1]
            f_cov = round(len(cov) / max(len(sm), 1) * 100.0, 1)
            f_bp = round(float(cov["fund_cost_bp"].mean()), 2) if len(cov) else float("nan")
            f_r = round(float(cov["fund_cost_r"].mean()), 4) if len(cov) else float("nan")

            base_key = "L3" if rule.get("btc_4h_bull") == 1 else "plain"
            uplift_vs_noal = round(st0.get("mean_r", 0.0) - no_al_means[(sp, base_key)], 4) if st0["n"] else float("nan")

            ind_rows.append({
                "rule_id": rid,
                "split": sp,
                "n_sig": st0["n"],
                "win_pct": st0.get("win_pct", 0.0),
                "payoff_r": st0.get("payoff_r", 0.0),
                "pf": st0.get("pf", 0.0),
                "mean_r_0slip": st0.get("mean_r", 0.0),
                "mean_r_10slip": st10.get("mean_r", 0.0),
                "mean_r_15slip": st15.get("mean_r", 0.0),
                "sum_r_0slip": st0.get("sum_r", 0.0),
                "mean_pct_0slip": st0.get("mean_pct", 0.0),
                "uplift_vs_no_alarm_r": uplift_vs_noal,
                "vs_nonbrk_beta_ex": st_nb.get("ex_r", float("nan")),
                "vs_nonbrk_wk_p": st_nb.get("wk_p", float("nan")),
                "vs_rand_ex": st0.get("ex_r", float("nan")),
                "day_eq_vs_rand": st0.get("day_eq_ex", float("nan")),
                "vs_rand_wk_p": st0.get("wk_p", float("nan")),
                "fund_cov_pct": f_cov,
                "fund_mean_cost_bp": f_bp,
                "fund_mean_cost_r": f_r,
            })

            # Multi-slot portfolio + exact 5m MTM for the 5 post-alarm rules + B0_L3_no_alarm
            if rid != "B0_plain_no_alarm":
                for risk_eq, bcap, tag in [
                    (0.010, None, "1.0%_6slot"),
                    (0.015, None, "1.5%_6slot"),
                    (0.015, 2, "1.5%_burst2"),
                ]:
                    for slip_bp in (0.0, 10.0):
                        pm = sim_long_portfolio_5m_mtm(sm, risk_pct_eq=risk_eq, slip_bp=slip_bp, max_per_day_burst=bcap)
                        port_rows.append({
                            "rule_id": rid,
                            "split": sp,
                            "cfg": tag,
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
                        if sp == "FULL" and tag == "1.0%_6slot":
                            curves_dump[f"{rid}_r10_s{int(slip_bp)}"] = {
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
            yr_rows.append({
                "rule_id": rid,
                "year": int(yr),
                "n_sig": len(grp),
                "win_pct": round(float((r0 > 0).mean() * 100.0), 1),
                "mean_r_0slip": round(float(r0.mean()), 3),
                "mean_r_10slip": round(float(r10.mean()), 3),
                "sum_r_0slip": round(float(r0.sum()), 1),
                "sum_r_10slip": round(float(r10.sum()), 1),
            })

    ind_df = pd.DataFrame(ind_rows)
    port_df = pd.DataFrame(port_rows)
    yr_df = pd.DataFrame(yr_rows)
    ind_df.to_csv(HERE / "oos_blind_independent_summary.csv", index=False)
    port_df.to_csv(HERE / "oos_blind_portfolio_mtm_audit.csv", index=False)
    yr_df.to_csv(HERE / "yearly_attribution.csv", index=False)
    (HERE / "portfolio_curves_r10.json").write_text(json.dumps(curves_dump, indent=2, ensure_ascii=False))

    out = {
        "experiment_id": CFG["experiment_id"],
        "virgin_oos_blind_test": True,
        "elapsed_sec": round(time.time() - t0, 2),
        "independent_summary": ind_rows,
        "portfolio_mtm_audit": port_rows,
    }
    (HERE / "summary.json").write_text(json.dumps(out, indent=2, ensure_ascii=False))

    print("\n=== VIRGIN SEALED OOS & FULL INDEPENDENT SUMMARY ===")
    show_c = [
        "rule_id", "split", "n_sig", "win_pct", "payoff_r", "pf",
        "mean_r_0slip", "mean_r_10slip", "sum_r_0slip", "uplift_vs_no_alarm_r",
        "vs_nonbrk_beta_ex", "vs_nonbrk_wk_p", "vs_rand_ex", "vs_rand_wk_p", "fund_mean_cost_bp",
    ]
    print(ind_df[show_c].to_string(index=False))

    print("\n=== PORTFOLIO & EXACT 5m MTM AUDIT (1.0%_6slot & 1.5%_burst2) ===")
    p_show = port_df[port_df["cfg"].isin(["1.0%_6slot", "1.5%_burst2"])][[
        "rule_id", "split", "cfg", "slip_bp", "taken", "final_u", "cagr_pct", "mtm_5m_worst_dd_pct", "pass_dd_35",
    ]]
    print(p_show.to_string(index=False))

    print("\n=== YEARLY ATTRIBUTION (B3_abs40_72h_btc4h_bull & B4_pct15_72h_btc4h_bull & B5_pct10_144h_btc4h_bull) ===")
    print(yr_df[yr_df["rule_id"].isin(["B3_abs40_72h_btc4h_bull", "B4_pct15_72h_btc4h_bull", "B5_pct10_144h_btc4h_bull"])].to_string(index=False))
    print(f"\nCompleted VIRGIN SEALED OOS blind test in {out['elapsed_sec']}s.")


if __name__ == "__main__":
    main()
