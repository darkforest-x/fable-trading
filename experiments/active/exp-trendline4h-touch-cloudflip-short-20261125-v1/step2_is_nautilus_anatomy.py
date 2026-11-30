"""Step 2 (STRICTLY IS-ONLY): Single-shot NautilusTrader 1.231.0 5m anatomy of 4H-touch -> 15m/1H cloudflip shorts.

STRICT ANTI-LEAKAGE GUARANTEE:
  Filters candidates strictly to split == 'IS' and entry_ms < OOS_START_MS, and truncates 5m bars
  at hard_end_ms = OOS_START_MS so NO OOS price bar ever enters memory during IS anatomy & locking.

Run with:
  /Users/zhangzc/.local/bin/nautilus-python \
    experiments/active/exp-trendline4h-touch-cloudflip-short-20261125-v1/step2_is_nautilus_anatomy.py
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from nautilus_runner import run_nautilus_batch, summarize_paired_stats

CFG = json.loads((HERE / "config.json").read_text())
OOS_START_MS = int(CFG["splits"]["oos_start_ms"])


def main() -> None:
    t0 = time.time()
    sigs = pd.read_parquet(HERE / "candidates_signals.parquet")
    ctrls = pd.read_parquet(HERE / "candidates_controls.parquet")

    # HARD IS-ONLY FILTER
    sigs_is = sigs[sigs["split"] == "IS"].copy()
    ctrls_is = ctrls[ctrls["split"] == "IS"].copy()
    assert int(sigs_is["entry_ms"].max()) < OOS_START_MS, "OOS leak in IS signals!"
    assert int(ctrls_is["entry_ms"].max()) < OOS_START_MS, "OOS leak in IS controls!"

    # Unified entries table for NautilusTrader
    e_sig = sigs_is[["signal_id", "tf", "symbol", "split", "entry_ms", "stop_px"]].copy()
    e_sig["trade_id"] = e_sig["signal_id"]
    e_sig["matched_signal_id"] = e_sig["signal_id"]
    e_sig["kind"] = "signal"

    e_ctrl = ctrls_is[["ctrl_id", "matched_signal_id", "kind", "tf", "symbol", "split", "entry_ms", "stop_px"]].rename(
        columns={"ctrl_id": "trade_id"},
    )
    entries_all = pd.concat([
        e_sig[["trade_id", "matched_signal_id", "kind", "tf", "symbol", "split", "entry_ms", "stop_px"]],
        e_ctrl[["trade_id", "matched_signal_id", "kind", "tf", "symbol", "split", "entry_ms", "stop_px"]],
    ], ignore_index=True)

    arm_paths = [
        ("E1_cloud_flip_exit", "OHLC"),
        ("E2_fixed_tp3r", "OHLC"),
        ("E2_fixed_tp3r", "OLHC"),
        ("E3_fixed_tp4r", "OHLC"),
        ("E4_fixed_tp5r", "OHLC"),
    ]
    print(f"Running NautilusTrader 1.231.0 5m on IS-ONLY ({len(entries_all)} entries x {len(arm_paths)} arms)...")
    res_is = run_nautilus_batch(entries_all, arm_paths, hard_end_ms=OOS_START_MS, max_workers=8)
    assert int(res_is["exit_ms"].max()) <= OOS_START_MS, "OOS bar leaked into IS execution!"

    # Merge causal signal features onto IS signal results
    sig_feats = sigs_is.drop(columns=["symbol", "tf", "split", "entry_ms", "stop_px"])
    res_is.to_parquet(HERE / "is_nautilus_results.parquet", index=False)

    # 1. Core Baseline Matrix: (15m / 1H) x (E1..E4) vs random_ctrl & cloudflip_ctrl
    base_rows: list[dict[str, Any]] = []
    for tf_name in ("15m", "1h"):
        for arm, pmode in [
            ("E1_cloud_flip_exit", "NA_NO_TP"),
            ("E2_fixed_tp3r", "OHLC"),
            ("E2_fixed_tp3r", "OLHC"),
            ("E3_fixed_tp4r", "OHLC"),
            ("E4_fixed_tp5r", "OHLC"),
        ]:
            sub = res_is[(res_is["tf"] == tf_name) & (res_is["arm"] == arm) & (res_is["path_mode"] == pmode)]
            s_sub = sub[sub["kind"] == "signal"]
            r_sub = sub[sub["kind"] == "random_ctrl"]
            c_sub = sub[sub["kind"] == "cloudflip_ctrl"]
            st_r = summarize_paired_stats(s_sub, r_sub, "net_r_0slip", seed=101)
            st_c = summarize_paired_stats(s_sub, c_sub, "net_r_0slip", seed=202)
            st_r10 = summarize_paired_stats(s_sub, r_sub, "net_r_10slip", seed=303)
            base_rows.append({
                "tf": tf_name,
                "arm": arm,
                "path_mode": pmode,
                "n_sig": st_r["n_sig"],
                "win_pct": st_r["win_pct"],
                "payoff_r": st_r["payoff_r"],
                "pf": st_r["pf"],
                "mean_r_0slip": st_r["mean_r"],
                "mean_r_10slip": st_r10["mean_r"],
                "sum_r_0slip": st_r["sum_r"],
                "mean_pct": st_r["mean_pct"],
                "vs_rand_ex_r": st_r["excess_r"],
                "vs_rand_day_eq": st_r["day_eq_excess_r"],
                "vs_rand_wk_p": st_r["wk_p"],
                "vs_cflip_ex_r": st_c["excess_r"],
                "vs_cflip_wk_p": st_c["wk_p"],
                "mean_hold_h": st_r["mean_hold_h"],
            })
    base_df = pd.DataFrame(base_rows)
    base_df.to_csv(HERE / "is_baseline_matrix.csv", index=False)
    print("\n=== [IS-ONLY] BASELINE MATRIX (4H Touch -> 15m/1H CloudFlip Short) ===")
    print(base_df.to_string(index=False))

    # 2. Univariate Quality Factor Screen (IS-ONLY) on E1_cloud_flip_exit & E2_fixed_tp3r & E4_fixed_tp5r
    factor_rows: list[dict[str, Any]] = []
    for tf_name in ("15m", "1h"):
        for arm, pmode in [("E1_cloud_flip_exit", "NA_NO_TP"), ("E2_fixed_tp3r", "OHLC"), ("E4_fixed_tp5r", "OHLC")]:
            sub = res_is[(res_is["tf"] == tf_name) & (res_is["arm"] == arm) & (res_is["path_mode"] == pmode)]
            s_full = sub[sub["kind"] == "signal"].merge(sig_feats, left_on="trade_id", right_on="signal_id", how="left")
            r_full = sub[sub["kind"] == "random_ctrl"]
            c_full = sub[sub["kind"] == "cloudflip_ctrl"]

            filters: list[tuple[str, pd.Series]] = [
                ("F0_all", pd.Series(True, index=s_full.index)),
                ("F1_h1_also_red", s_full["h1_is_red_at_flip"] == 1),
                ("F2_btc_4h_bear", s_full["btc_4h_bull"] == 0),
                ("F3_btc_1h_bear", s_full["btc_1h_bull"] == 0),
                ("F4_btc30d_le_15pct", s_full["btc_trend_30d"] <= 0.15),
                ("F5_cohort_touch_ge3", s_full["cohort_1h_touch_4h_n"] >= 3),
                ("F6_mkt_pct_lined_ge15", s_full["mkt_4h_pct_lined_touch"] >= 0.15),
                ("F7_pre_pump24_ge5", s_full["pre_pump_24h_pct"] >= 5.0),
                ("F8_pre_pump24_ge10", s_full["pre_pump_24h_pct"] >= 10.0),
                ("F9_turn_ge_30m", s_full["turn_ge_30m"] == 1),
                ("F10_turn_ge_50m", s_full["turn_ge_50m"] == 1),
                ("F11_wait_ge_4h", s_full["wait_h"] >= 4.0),
                ("F12_wait_le_12h", s_full["wait_h"] <= 12.0),
                ("F13_risk_3_to_8pct", (s_full["risk_pct"] >= 3.0) & (s_full["risk_pct"] <= 8.0)),
                ("F14_risk_le_5pct", s_full["risk_pct"] <= 5.0),
                ("F15_wick_reject_ge1pct", s_full["touch_wick_reject_pct"] >= 1.0),
            ]
            for fname, mask in filters:
                sm = s_full[mask.fillna(False)]
                if len(sm) < 15:
                    continue
                kept_ids = set(sm["trade_id"])
                rm = r_full[r_full["matched_signal_id"].isin(kept_ids)]
                cm = c_full[c_full["matched_signal_id"].isin(kept_ids)]
                st_r = summarize_paired_stats(sm, rm, "net_r_0slip", seed=401)
                st_c = summarize_paired_stats(sm, cm, "net_r_0slip", seed=402)
                st_10 = summarize_paired_stats(sm, rm, "net_r_10slip", seed=403)
                factor_rows.append({
                    "tf": tf_name,
                    "arm": arm,
                    "filter_id": fname,
                    "n_sig": st_r["n_sig"],
                    "win_pct": st_r["win_pct"],
                    "payoff_r": st_r["payoff_r"],
                    "pf": st_r["pf"],
                    "mean_r_0slip": st_r["mean_r"],
                    "mean_r_10slip": st_10["mean_r"],
                    "sum_r": st_r["sum_r"],
                    "vs_rand_ex_r": st_r["excess_r"],
                    "vs_rand_wk_p": st_r["wk_p"],
                    "vs_cflip_ex_r": st_c["excess_r"],
                    "vs_cflip_wk_p": st_c["wk_p"],
                })
    fac_df = pd.DataFrame(factor_rows)
    fac_df.to_csv(HERE / "is_univariate_factor_screen.csv", index=False)

    print("\n=== [IS-ONLY] TOP UNIVARIATE FACTORS (sorted by mean_r_10slip, n_sig >= 30) ===")
    top_f = fac_df[fac_df["n_sig"] >= 30].sort_values("mean_r_10slip", ascending=False).head(25)
    print(top_f.to_string(index=False))

    # Yearly breakdown on IS for the two base cloud-flip exits
    print("\n=== [IS-ONLY] YEARLY BREAKDOWN (E1_cloud_flip_exit & E4_fixed_tp5r) ===")
    for tf_name in ("15m", "1h"):
        for arm, pm in [("E1_cloud_flip_exit", "NA_NO_TP"), ("E4_fixed_tp5r", "OHLC")]:
            s_sub = res_is[(res_is["tf"] == tf_name) & (res_is["arm"] == arm) & (res_is["path_mode"] == pm) & (res_is["kind"] == "signal")].copy()
            s_sub["year"] = pd.to_datetime(s_sub["entry_ms"], unit="ms", utc=True).dt.year
            yg = s_sub.groupby("year").agg(
                n=("net_r_0slip", "count"),
                win=("net_r_0slip", lambda x: round(float((x > 0).mean() * 100), 1)),
                mean_r0=("net_r_0slip", lambda x: round(float(x.mean()), 3)),
                mean_r10=("net_r_10slip", lambda x: round(float(x.mean()), 3)),
                sum_r0=("net_r_0slip", lambda x: round(float(x.sum()), 1)),
            ).reset_index()
            print(f"\n--- {tf_name} | {arm} ---")
            print(yg.to_string(index=False))

    print(f"\nCompleted IS-ONLY Nautilus anatomy in {time.time() - t0:.2f}s.")


if __name__ == "__main__":
    main()
