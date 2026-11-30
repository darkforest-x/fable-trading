#!/usr/bin/env python3
"""IS-ONLY (2020-03 to 2025-06) Stages 2, 3, 4: Zero-error full-precision single-variable iteration.

Strictly NEVER reads OOS (2025-07 to 2026-10). Every arm runs natively in NautilusTrader 1.231.0
with real OKX Lv1 fees (maker 2bp / taker 5bp) and 1:2 equal-risk matched random short controls.

Run with: /Users/zhangzc/.local/bin/nautilus-python experiments/active/exp-trendline4h-5m-wick-short-20261124-v1/run_is_stages_2_3_4.py
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from nautilus_eval import ArmSpec, evaluate_arm  # noqa: E402


def run_batch(cat: pd.DataFrame, title: str, arms: list[ArmSpec]) -> list[dict]:
    print(f"\n================ {title} ================", flush=True)
    print(
        f"{'ARM':28s} | {'Elig':>4s} {'Fill':>4s} {'N':>4s} | {'Win%':>5s} {'PayR':>5s} | "
        f"{'GrossR':>7s} {'FeeR':>6s} {'NetR':>7s} {'PF':>5s} | {'CtlR':>7s} {'ExcsR':>7s} {'pVal':>6s} | "
        f"{'S5R':>7s} {'S10R':>7s} | {'MedRk':>5s} {'HoldH':>5s}",
        flush=True,
    )
    print("-" * 158, flush=True)
    out = []
    for spec in arms:
        s, df = evaluate_arm(cat, spec, split="IS", include_controls=True, max_workers=8)
        # Also attach BTC regime split on IS for diagnostic clarity
        if len(df):
            sig_df = df[df["kind"] == "signal"]
            btc_diag = {}
            for flag, lbl in ((1, "btc_bear"), (0, "btc_bull")):
                sub = sig_df[sig_df["btc_4h_bear"] == flag]
                if len(sub):
                    btc_diag[lbl] = {
                        "n": int(len(sub)),
                        "win_pct": round(float((sub["net_r"] > 0).mean() * 100.0), 1),
                        "mean_net_r": round(float(sub["net_r"].mean()), 3),
                    }
            s["btc_regime_is"] = btc_diag
        out.append(s)
        sg = s["signal"]
        ct = s.get("control") or {}
        pv = s.get("paired_vs_control") or {}
        if sg.get("n", 0) == 0:
            print(f"{spec.name:28s} | n=0", flush=True)
            continue
        p_str = f"{pv['day_sign_flip_p']:.3f}" if pv.get("day_sign_flip_p") is not None else "  —  "
        print(
            f"{spec.name:28s} | {s['eligible_signals']:4d} {s['fill_rate_pct']:3.0f}% {sg['n']:4d} | "
            f"{sg['win_pct']:5.1f} {sg['payoff_r']:5.2f} | "
            f"{sg['mean_gross_r']:+7.3f} {sg['mean_fee_r']:6.3f} {sg['mean_net_r']:+7.3f} {sg['pf_r']:5.2f} | "
            f"{ct.get('mean_net_r', 0.0):+7.3f} {pv.get('excess_r', 0.0):+7.3f} {p_str:>6s} | "
            f"{sg['slip5_mean_r']:+7.3f} {sg['slip10_mean_r']:+7.3f} | {sg['med_risk_pct']:4.2f}% {sg['med_hold_h']:5.1f}",
            flush=True,
        )
    return out


def main() -> None:
    t0 = time.time()
    cat = pd.read_csv(HERE / "events_catalog.csv")
    all_results: dict[str, list[dict]] = {}

    # Stage 2 (Zero-error re-verification of wide plateau + entry mode on surge platform)
    f_r8 = lambda d: (d["reclaim_pct"] >= 0.5) & (d["runup_4h_pct"] >= 8.0)
    f_r10 = lambda d: (d["reclaim_pct"] >= 0.5) & (d["runup_4h_pct"] >= 10.0)
    f_r12 = lambda d: (d["reclaim_pct"] >= 0.5) & (d["runup_4h_pct"] >= 12.0)
    f_r15 = lambda d: (d["reclaim_pct"] >= 0.5) & (d["runup_4h_pct"] >= 15.0)
    f_r1h6 = lambda d: (d["reclaim_pct"] >= 0.5) & (d["runup_1h_pct"] >= 6.0)

    all_results["stage2_surge_plateau_and_entry"] = run_batch(cat, "STAGE 2 (IS): SURGE PLATEAU & ENTRY MODE (SINGLE-VARIABLE)", [
        ArmSpec("B0_all_rec05_clean", lambda d: d["reclaim_pct"] >= 0.5, entry_kind="close", target_r=2.0),
        ArmSpec("S2_runup4h_8", f_r8, entry_kind="close", target_r=2.0),
        ArmSpec("S2_runup4h_10", f_r10, entry_kind="close", target_r=2.0),
        ArmSpec("S2_runup4h_12", f_r12, entry_kind="close", target_r=2.0),
        ArmSpec("S2_runup4h_15", f_r15, entry_kind="close", target_r=2.0),
        ArmSpec("S2_runup1h_6", f_r1h6, entry_kind="close", target_r=2.0),
        # Single-variable entry mechanics on the wide runup4h>=10% platform:
        ArmSpec("S2_r10_confirm_brk_low", f_r10, entry_kind="confirm_break_low", confirm_bars=3, target_r=2.0),
        ArmSpec("S2_r10_confirm_red1b", f_r10, entry_kind="confirm_red_1b", target_r=2.0),
        ArmSpec("S2_r10_limit_retest35", f_r10, entry_kind="limit_retest", limit_retrace=0.35, limit_expire_bars=6, target_r=2.0),
        ArmSpec("S2_r10_limit_retest50", f_r10, entry_kind="limit_retest", limit_retrace=0.50, limit_expire_bars=6, target_r=2.0),
        ArmSpec("S2_r10_limit_at_line", f_r10, entry_kind="limit_at_line", limit_expire_bars=6, target_r=2.0),
    ])

    # Stage 3: Single-variable stop buffer & time-stop on the runup4h>=10% close-entry platform
    all_results["stage3_stop_and_time"] = run_batch(cat, "STAGE 3 (IS): STOP BUFFER & TIME EXIT (SINGLE-VARIABLE ON r10)", [
        ArmSpec("S3_stop_wick_high", f_r10, entry_kind="close", stop_kind="wick_high", target_r=2.0, max_hold_bars=864),
        ArmSpec("S3_stop_atr05", f_r10, entry_kind="close", stop_kind="wick_atr", stop_mult=0.5, target_r=2.0, max_hold_bars=864),
        ArmSpec("S3_stop_atr10", f_r10, entry_kind="close", stop_kind="wick_atr", stop_mult=1.0, target_r=2.0, max_hold_bars=864),
        ArmSpec("S3_stop_pct05", f_r10, entry_kind="close", stop_kind="wick_pct", stop_mult=0.005, target_r=2.0, max_hold_bars=864),
        ArmSpec("S3_stop_pct10", f_r10, entry_kind="close", stop_kind="wick_pct", stop_mult=0.010, target_r=2.0, max_hold_bars=864),
        ArmSpec("S3_time_4h", f_r10, entry_kind="close", stop_kind="wick_high", target_r=2.0, max_hold_bars=48),
        ArmSpec("S3_time_12h", f_r10, entry_kind="close", stop_kind="wick_high", target_r=2.0, max_hold_bars=144),
        ArmSpec("S3_time_24h", f_r10, entry_kind="close", stop_kind="wick_high", target_r=2.0, max_hold_bars=288),
        ArmSpec("S3_time_72h", f_r10, entry_kind="close", stop_kind="wick_high", target_r=2.0, max_hold_bars=864),
    ])

    # Stage 4: Single-variable exit structure (win rate vs payoff trade-off) on r10 close-entry platform
    all_results["stage4_exit_structure"] = run_batch(cat, "STAGE 4 (IS): EXIT STRUCTURE (SINGLE-VARIABLE ON r10)", [
        ArmSpec("S4_tp_1_5r", f_r10, entry_kind="close", stop_kind="wick_high", exit_kind="fixed_r", target_r=1.5),
        ArmSpec("S4_tp_2_0r", f_r10, entry_kind="close", stop_kind="wick_high", exit_kind="fixed_r", target_r=2.0),
        ArmSpec("S4_tp_2_5r", f_r10, entry_kind="close", stop_kind="wick_high", exit_kind="fixed_r", target_r=2.5),
        ArmSpec("S4_tp_3_0r", f_r10, entry_kind="close", stop_kind="wick_high", exit_kind="fixed_r", target_r=3.0),
        ArmSpec("S4_tp_4_0r", f_r10, entry_kind="close", stop_kind="wick_high", exit_kind="fixed_r", target_r=4.0),
        ArmSpec("S4_be10_tp25", f_r10, entry_kind="close", stop_kind="wick_high", exit_kind="be_fixed_r", be_r=1.0, target_r=2.5),
        ArmSpec("S4_be10_tp30", f_r10, entry_kind="close", stop_kind="wick_high", exit_kind="be_fixed_r", be_r=1.0, target_r=3.0),
        ArmSpec("S4_retrace_50pct", f_r10, entry_kind="close", stop_kind="wick_high", exit_kind="runup_retrace", target_retrace=0.50),
        ArmSpec("S4_retrace_65pct", f_r10, entry_kind="close", stop_kind="wick_high", exit_kind="runup_retrace", target_retrace=0.65),
        ArmSpec("S4_h1_cloud_exit", f_r10, entry_kind="close", stop_kind="wick_high", exit_kind="h1_cloud"),
    ])

    (HERE / "is_stages_2_3_4.json").write_text(json.dumps(all_results, indent=2, ensure_ascii=False))
    print(f"\nAll IS Stages 2-3-4 completed in {time.time()-t0:.1f}s -> {HERE / 'is_stages_2_3_4.json'}", flush=True)


if __name__ == "__main__":
    main()
