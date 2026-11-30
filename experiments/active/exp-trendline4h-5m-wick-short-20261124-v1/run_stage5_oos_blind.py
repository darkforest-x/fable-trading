#!/usr/bin/env python3
"""Stage 5: Sealed OOS Blind Test (2025-07-01 to 2026-10-27) + OLHC Sensitivity + Realistic Portfolio Simulation.

Evaluates ONLY the 3 simple pre-locked candidate strategies selected from IS Stages 1-4:
  - C1_runup4h10_atr10_tp2r:     4H surge >= 10% + 5m reclaim >= 0.5% + stop(wick+1*ATR5m) + 2R limit TP
  - C2_runup1h6_atr10_tp2r:      1H surge >= 6%  + 5m reclaim >= 0.5% + stop(wick+1*ATR5m) + 2R limit TP
  - C3_runup4h10_atr10_retrace50: 4H surge >= 10% + 5m reclaim >= 0.5% + stop(wick+1*ATR5m) + 50% surge-retrace TP

Run with: /Users/zhangzc/.local/bin/nautilus-python experiments/active/exp-trendline4h-5m-wick-short-20261124-v1/run_stage5_oos_blind.py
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
sys.path.insert(0, str(HERE))

from nautilus_eval import ArmSpec, evaluate_arm  # noqa: E402


def simulate_portfolio(
    trades_df: pd.DataFrame,
    *,
    initial_equity: float = 1000.0,
    risk_frac: float = 0.02,
    max_leverage_per_trade: float = 3.0,
    max_concurrent: int = 3,
    extra_taker_slip_bp: float = 0.0,
) -> dict[str, Any]:
    """Chronological wallet simulation on NautilusTrader fills with strict concurrency & leverage caps.

    No look-ahead: admission checks only active open trades at `entry_time_ms`; notional is sized by
    `min(equity * risk_frac / risk_pct, equity * max_leverage_per_trade)`.
    """
    if trades_df.empty:
        return {"taken": 0, "skipped_busy": 0}

    df = trades_df.copy()
    # Entry fills at trigger 5m close (ts + 5m); exit_time comes directly from NautilusTrader
    df["entry_ms"] = df["ts"].astype("int64") + 300_000
    df["entry_time"] = pd.to_datetime(df["entry_ms"], unit="ms", utc=True).astype(str)
    df["exit_ms"] = pd.to_datetime(df["exit_time"], utc=True).dt.as_unit("ms").astype("int64")
    df = df.sort_values(["entry_ms", "symbol"]).reset_index(drop=True)

    equity = initial_equity
    peak = initial_equity
    max_dd = 0.0
    active: list[tuple[int, float]] = []  # (exit_ms, pnl_usd_reserved_placeholder)
    # Use event queue: settle positions whose exit_ms <= next entry_ms before sizing next trade!
    open_positions: list[dict[str, Any]] = []
    ledger: list[dict[str, Any]] = []
    skipped_busy = 0
    consec_loss = 0
    max_consec_loss = 0

    def settle_until(now_ms: int) -> None:
        nonlocal equity, peak, max_dd, open_positions, consec_loss, max_consec_loss
        closing = [p for p in open_positions if p["exit_ms"] <= now_ms]
        closing.sort(key=lambda x: x["exit_ms"])
        open_positions = [p for p in open_positions if p["exit_ms"] > now_ms]
        for p in closing:
            equity += p["pnl_usd"]
            if equity > peak:
                peak = equity
            dd = (peak - equity) / peak * 100.0 if peak > 0 else 0.0
            if dd > max_dd:
                max_dd = dd
            if p["pnl_usd"] < 0:
                consec_loss += 1
                max_consec_loss = max(max_consec_loss, consec_loss)
            else:
                consec_loss = 0
            p["equity_after"] = round(equity, 2)
            ledger.append(p)

    for r in df.itertuples(index=False):
        entry_ms = int(r.entry_ms)
        exit_ms = int(r.exit_ms)
        settle_until(entry_ms)

        if len(open_positions) >= max_concurrent or any(p["symbol"] == r.symbol for p in open_positions):
            skipped_busy += 1
            continue

        risk_pct = float(r.risk) / float(r.entry)
        if risk_pct <= 0 or equity <= 10.0:
            continue

        # Size position: target `risk_frac` equity risk, capped at `max_leverage_per_trade * equity` notional
        notional_by_risk = equity * risk_frac / risk_pct
        notional = min(notional_by_risk, equity * max_leverage_per_trade)
        eff_risk_usd = notional * risk_pct

        net_r = float(r.net_r)
        if extra_taker_slip_bp > 0:
            net_r = net_r - int(r.taker_legs) * (extra_taker_slip_bp / 10000.0) / risk_pct

        pnl_usd = eff_risk_usd * net_r
        open_positions.append({
            "event_id": str(r.event_id),
            "symbol": str(r.symbol),
            "split": str(r.split),
            "year": int(r.year),
            "entry_ms": entry_ms,
            "exit_ms": exit_ms,
            "entry_time": str(r.entry_time),
            "exit_time": str(r.exit_time),
            "notional_usd": round(notional, 2),
            "risk_usd": round(eff_risk_usd, 2),
            "net_r": round(net_r, 4),
            "pnl_usd": round(pnl_usd, 4),
        })

    settle_until(10**18)
    led_df = pd.DataFrame(ledger)
    wins = (led_df["pnl_usd"] > 0).mean() * 100.0 if len(led_df) else 0.0
    total_ret_pct = (equity / initial_equity - 1.0) * 100.0

    # Monthly PnL stats
    monthly = {}
    if len(led_df):
        led_df["ym"] = pd.to_datetime(led_df["exit_ms"], unit="ms", utc=True).dt.strftime("%Y-%m")
        m_pnl = led_df.groupby("ym")["pnl_usd"].sum()
        pos_months = int((m_pnl > 0).sum())
        tot_months = int(len(m_pnl))
        worst_m = round(float(m_pnl.min()), 2)
        best_m = round(float(m_pnl.max()), 2)
    else:
        pos_months = tot_months = 0
        worst_m = best_m = 0.0

    return {
        "initial_usd": initial_equity,
        "final_usd": round(equity, 2),
        "total_return_pct": round(total_ret_pct, 2),
        "max_drawdown_pct": round(max_dd, 2),
        "taken": int(len(led_df)),
        "skipped_busy": int(skipped_busy),
        "win_pct": round(float(wins), 2),
        "mean_net_r": round(float(led_df["net_r"].mean()), 4) if len(led_df) else 0.0,
        "max_consec_loss": int(max_consec_loss),
        "positive_months": f"{pos_months}/{tot_months}",
        "worst_month_usd": worst_m,
        "best_month_usd": best_m,
        "ledger": led_df,
    }


def main() -> None:
    t0 = time.time()
    cat = pd.read_csv(HERE / "events_catalog.csv")

    f_r4h10 = lambda d: (d["reclaim_pct"] >= 0.5) & (d["runup_4h_pct"] >= 10.0)
    f_r1h6 = lambda d: (d["reclaim_pct"] >= 0.5) & (d["runup_1h_pct"] >= 6.0)

    candidates = [
        ArmSpec("C1_runup4h10_atr10_tp2r", f_r4h10, entry_kind="close", stop_kind="wick_atr", stop_mult=1.0, exit_kind="fixed_r", target_r=2.0, max_hold_bars=864, intrabar_path="OHLC"),
        ArmSpec("C2_runup1h6_atr10_tp2r", f_r1h6, entry_kind="close", stop_kind="wick_atr", stop_mult=1.0, exit_kind="fixed_r", target_r=2.0, max_hold_bars=864, intrabar_path="OHLC"),
        ArmSpec("C3_runup4h10_atr10_retrace50", f_r4h10, entry_kind="close", stop_kind="wick_atr", stop_mult=1.0, exit_kind="runup_retrace", target_retrace=0.50, max_hold_bars=864, intrabar_path="OHLC"),
    ]

    report: dict[str, Any] = {"candidates": {}}
    print("\n================ STAGE 5: SEALED OOS BLIND TEST & FULL AUDIT ================", flush=True)
    print(
        f"{'CANDIDATE':30s} {'SPLIT':5s} | {'N':>4s} | {'Win%':>5s} {'PayR':>5s} | "
        f"{'GrossR':>7s} {'FeeR':>6s} {'NetR':>7s} {'PF':>5s} | {'CtlR':>7s} {'ExcsR':>7s} {'pVal':>6s} | "
        f"{'S5R':>7s} {'S10R':>7s} | {'OLHC_R':>7s}",
        flush=True,
    )
    print("-" * 155, flush=True)

    for spec in candidates:
        c_entry: dict[str, Any] = {}
        full_sig_frames = []

        for split in ("IS", "OOS"):
            s, df = evaluate_arm(cat, spec, split=split, include_controls=True, max_workers=8)
            # OLHC (stop-first conservative) intrabar sensitivity on signals
            olhc_spec = ArmSpec(
                spec.name + "_OLHC",
                spec.filter_fn,
                entry_kind=spec.entry_kind,
                stop_kind=spec.stop_kind,
                stop_mult=spec.stop_mult,
                exit_kind=spec.exit_kind,
                target_r=spec.target_r,
                target_retrace=spec.target_retrace,
                max_hold_bars=spec.max_hold_bars,
                intrabar_path="OLHC",
            )
            s_olhc, _ = evaluate_arm(cat, olhc_spec, split=split, include_controls=False, max_workers=8)
            olhc_r = s_olhc["signal"].get("mean_net_r", 0.0)

            sig_df = df[df["kind"] == "signal"].copy() if len(df) else pd.DataFrame()
            full_sig_frames.append(sig_df)

            # Save signal fills for OOS and IS audit
            sig_df.to_csv(HERE / f"fills_{spec.name}_{split}.csv", index=False)

            # Portfolio simulation (0bp and 5bp extra slippage stress)
            pf_0 = simulate_portfolio(sig_df, extra_taker_slip_bp=0.0)
            pf_5 = simulate_portfolio(sig_df, extra_taker_slip_bp=5.0)
            pf_0_clean = {k: v for k, v in pf_0.items() if k != "ledger"}
            pf_5_clean = {k: v for k, v in pf_5.items() if k != "ledger"}

            c_entry[split] = {
                "summary": s,
                "olhc_mean_net_r": olhc_r,
                "olhc_win_pct": s_olhc["signal"].get("win_pct", 0.0),
                "portfolio_3slot_2pct_risk_0slip": pf_0_clean,
                "portfolio_3slot_2pct_risk_5bp_slip": pf_5_clean,
            }

            sg = s["signal"]
            ct = s.get("control") or {}
            pv = s.get("paired_vs_control") or {}
            p_str = f"{pv['day_sign_flip_p']:.3f}" if pv.get("day_sign_flip_p") is not None else "  —  "
            print(
                f"{spec.name:30s} {split:5s} | {sg['n']:4d} | {sg['win_pct']:5.1f} {sg['payoff_r']:5.2f} | "
                f"{sg['mean_gross_r']:+7.3f} {sg['mean_fee_r']:6.3f} {sg['mean_net_r']:+7.3f} {sg['pf_r']:5.2f} | "
                f"{ct.get('mean_net_r', 0.0):+7.3f} {pv.get('excess_r', 0.0):+7.3f} {p_str:>6s} | "
                f"{sg['slip5_mean_r']:+7.3f} {sg['slip10_mean_r']:+7.3f} | {olhc_r:+7.3f}",
                flush=True,
            )

        # Full 2020-2026 combined portfolio simulation & ledger save
        all_sig = pd.concat(full_sig_frames, ignore_index=True)
        pf_all_0 = simulate_portfolio(all_sig, extra_taker_slip_bp=0.0)
        pf_all_5 = simulate_portfolio(all_sig, extra_taker_slip_bp=5.0)
        pf_all_0["ledger"].to_csv(HERE / f"ledger_{spec.name}_full.csv", index=False)
        c_entry["FULL_2020_2026"] = {
            "n_signals": int(len(all_sig)),
            "portfolio_3slot_2pct_risk_0slip": {k: v for k, v in pf_all_0.items() if k != "ledger"},
            "portfolio_3slot_2pct_risk_5bp_slip": {k: v for k, v in pf_all_5.items() if k != "ledger"},
        }
        report["candidates"][spec.name] = c_entry

    report["elapsed_sec"] = round(time.time() - t0, 2)
    (HERE / "stage5_oos_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print(f"\nStage 5 OOS Blind Audit completed in {time.time()-t0:.1f}s -> {HERE / 'stage5_oos_report.json'}", flush=True)


if __name__ == "__main__":
    main()
