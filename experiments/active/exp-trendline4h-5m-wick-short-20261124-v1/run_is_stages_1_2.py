#!/usr/bin/env python3
"""IS-ONLY (2020-03 to 2025-06) Stages 1 & 2: Baseline + Single-Variable Entry/Filter Sweep.

Run with: /Users/zhangzc/.local/bin/nautilus-python experiments/active/exp-trendline4h-5m-wick-short-20261124-v1/run_is_stages_1_2.py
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


def main() -> None:
    t0 = time.time()
    cat = pd.read_csv(HERE / "events_catalog.csv")
    print(f"Loaded catalog: {len(cat)} rows (IS signals={(cat['split'].eq('IS') & cat['kind'].eq('signal')).sum()})", flush=True)

    arms = [
        # Stage 1: Clean Baselines
        ArmSpec("S1_B0_rec05", lambda d: d["reclaim_pct"] >= 0.5, entry_kind="close", stop_kind="wick_high", exit_kind="fixed_r", target_r=2.0),
        ArmSpec("S1_B1_rec10", lambda d: d["reclaim_pct"] >= 1.0, entry_kind="close", stop_kind="wick_high", exit_kind="fixed_r", target_r=2.0),

        # Stage 2A: Single-variable pre-touch momentum / wick quality filters (on B0_rec05)
        ArmSpec("S2_A1_pierce05", lambda d: (d["reclaim_pct"] >= 0.5) & (d["pierce_pct"] >= 0.5), entry_kind="close", target_r=2.0),
        ArmSpec("S2_A2_pierce10", lambda d: (d["reclaim_pct"] >= 1.0) & (d["pierce_pct"] >= 1.0), entry_kind="close", target_r=2.0),
        ArmSpec("S2_A3_runup4h_8", lambda d: (d["reclaim_pct"] >= 0.5) & (d["runup_4h_pct"] >= 8.0), entry_kind="close", target_r=2.0),
        ArmSpec("S2_A4_runup4h_12", lambda d: (d["reclaim_pct"] >= 0.5) & (d["runup_4h_pct"] >= 12.0), entry_kind="close", target_r=2.0),
        ArmSpec("S2_A5_runup1h_5", lambda d: (d["reclaim_pct"] >= 0.5) & (d["runup_1h_pct"] >= 5.0), entry_kind="close", target_r=2.0),
        ArmSpec("S2_A6_uwr_05", lambda d: (d["reclaim_pct"] >= 0.5) & (d["upper_wick_ratio"] >= 0.5), entry_kind="close", target_r=2.0),
        ArmSpec("S2_A7_vol_3x", lambda d: (d["reclaim_pct"] >= 0.5) & (d["vol_ratio_5m"] >= 3.0), entry_kind="close", target_r=2.0),

        # Stage 2B: Single-variable entry confirmation (fight 10-minute squeeze)
        ArmSpec("S2_B1_brk_low_3b_rec05", lambda d: d["reclaim_pct"] >= 0.5, entry_kind="confirm_break_low", confirm_bars=3, target_r=2.0),
        ArmSpec("S2_B2_red_1b_rec05", lambda d: d["reclaim_pct"] >= 0.5, entry_kind="confirm_red_1b", target_r=2.0),
        ArmSpec("S2_B3_brk_low_3b_rec10", lambda d: d["reclaim_pct"] >= 1.0, entry_kind="confirm_break_low", confirm_bars=3, target_r=2.0),

        # Stage 2C: Single-variable Maker limit retest entry (cut fees + tighten stop)
        ArmSpec("S2_C1_lim35_rec05", lambda d: d["reclaim_pct"] >= 0.5, entry_kind="limit_retest", limit_retrace=0.35, limit_expire_bars=6, target_r=2.0),
        ArmSpec("S2_C2_lim50_rec10", lambda d: d["reclaim_pct"] >= 1.0, entry_kind="limit_retest", limit_retrace=0.50, limit_expire_bars=6, target_r=2.0),
        ArmSpec("S2_C3_lim_line_rec05", lambda d: d["reclaim_pct"] >= 0.5, entry_kind="limit_at_line", limit_expire_bars=6, target_r=2.0),
    ]

    summaries = []
    print(f"\n{'ARM':24s} | {'Elig':>4s} {'Fill':>5s} {'N':>4s} | {'Win%':>5s} {'PayR':>5s} | {'GrossR':>7s} {'FeeR':>6s} {'NetR':>7s} {'PF':>5s} | {'CtlR':>7s} {'ExcsR':>7s} {'pVal':>6s} | {'S5R':>7s} {'S10R':>7s} | {'MedRk':>5s}", flush=True)
    print("-" * 145, flush=True)

    for spec in arms:
        s, _ = evaluate_arm(cat, spec, split="IS", include_controls=True, max_workers=8)
        summaries.append(s)
        sg = s["signal"]
        ct = s.get("control") or {}
        pv = s.get("paired_vs_control") or {}
        if sg.get("n", 0) == 0:
            print(f"{spec.name:24s} | n=0", flush=True)
            continue
        p_str = f"{pv['day_sign_flip_p']:.3f}" if pv.get("day_sign_flip_p") is not None else "  —  "
        print(
            f"{spec.name:24s} | {s['eligible_signals']:4d} {s['fill_rate_pct']:4.0f}% {sg['n']:4d} | "
            f"{sg['win_pct']:5.1f} {sg['payoff_r']:5.2f} | "
            f"{sg['mean_gross_r']:+7.3f} {sg['mean_fee_r']:6.3f} {sg['mean_net_r']:+7.3f} {sg['pf_r']:5.2f} | "
            f"{ct.get('mean_net_r', 0.0):+7.3f} {pv.get('excess_r', 0.0):+7.3f} {p_str:>6s} | "
            f"{sg['slip5_mean_r']:+7.3f} {sg['slip10_mean_r']:+7.3f} | {sg['med_risk_pct']:4.2f}%",
            flush=True,
        )

    (HERE / "is_stages_1_2.json").write_text(json.dumps(summaries, indent=2, ensure_ascii=False))
    print(f"\nStages 1-2 IS completed in {time.time()-t0:.1f}s -> {HERE / 'is_stages_1_2.json'}", flush=True)


if __name__ == "__main__":
    main()
