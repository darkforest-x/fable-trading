"""Generate key audit figures for Phase 1 (L3 + S1 Full-Market 632-coin 5m & 680-coin 1H study).

Run with:
  /Users/zhangzc/.local/bin/vectorbt-python experiments/active/exp-trendline4h-l3s1-fullmarket-20261124-v1/plot_phase1.py
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
FIG_DIR = HERE / "figures"
FIG_DIR.mkdir(exist_ok=True)

OOS_START_DT = pd.Timestamp("2025-07-01T00:00:00Z")

plt.rcParams.update({
    "figure.facecolor": "white",
    "axes.facecolor": "#fafafa",
    "axes.grid": True,
    "grid.alpha": 0.35,
    "font.size": 10,
})


def plot_equity_and_mtm() -> None:
    curve_dir = HERE / "curves"
    specs = [
        ("L3S1_frozen_risk1.0%_strict__S0_okx_fee_only_0bp", "Equal-Risk 1.0% (Fee Only)", "#1f77b4", "-"),
        ("L3S1_frozen_risk1.2%_strict__S0_okx_fee_only_0bp", "Equal-Risk 1.2% (Fee Only)", "#2ca02c", "-"),
        ("L3S1_frozen_risk1.5%_strict__S0_okx_fee_only_0bp", "Equal-Risk 1.5% (Fee Only)", "#d62728", "-"),
        ("L3S1_frozen_risk1.2%_strict__S1_slip10bp_0fund", "Equal-Risk 1.2% (+10bp Slip)", "#ff7f0e", "--"),
        ("L3S1_asym_L1.2%_S0.6%_burst1_strict__S0_okx_fee_only_0bp", "Asym L1.2%/S0.6% Burst1 (Fee Only)", "#9467bd", "-."),
    ]
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(13, 8.5), sharex=True, gridspec_kw={"height_ratios": [2.2, 1.2]})
    for fname, label, color, ls in specs:
        p = curve_dir / f"{fname}.parquet"
        if not p.exists():
            continue
        df = pd.read_parquet(p)
        dt = pd.to_datetime(df["ts_ms"], unit="ms", utc=True)
        ax1.plot(dt, df["mtm_close_eq"], label=label, color=color, linestyle=ls, linewidth=1.6)
        ax2.plot(dt, -df["dd_worst_pct"], label=label, color=color, linestyle=ls, linewidth=1.3)

    ax1.axvline(OOS_START_DT, color="#333333", linestyle=":", linewidth=1.6, label="Sealed OOS Start (2025-07-01)")
    ax2.axvline(OOS_START_DT, color="#333333", linestyle=":", linewidth=1.6)
    ax2.axhline(-35.0, color="#c0392b", linestyle="--", linewidth=1.4, label="35% Max DD Red Line")

    ax1.set_yscale("log")
    ax1.set_ylabel("Hourly MTM Equity (USDT, log scale)")
    ax1.set_title("Phase 1 Full-Market 632-Coin 5m (L3 + S1): Strict-Margin Hourly MTM Equity & Worst Underwater DD")
    ax1.legend(loc="upper left", fontsize=8.5, ncol=2)

    ax2.set_ylabel("Hourly Worst MTM Drawdown (%)")
    ax2.set_xlabel("UTC Time (IS: 2020-03 ~ 2025-06 | Sealed OOS: 2025-07 ~ 2026-10-27)")
    ax2.legend(loc="lower left", fontsize=8.5, ncol=2)

    fig.tight_layout()
    fig.savefig(FIG_DIR / "fig1_equity_mtm_is_oos.png", dpi=160)
    plt.close(fig)


def plot_yearly_attribution() -> None:
    yr = pd.read_csv(HERE / "yearly_attribution.csv")
    periods = sorted(yr["period_bucket"].unique())
    l3 = yr[yr["scenario"] == "L3_1h_break_btc_bull_long"].set_index("period_bucket").reindex(periods)
    s1 = yr[yr["scenario"] == "S1_4h_break_reclaim_short"].set_index("period_bucket").reindex(periods)

    x = np.arange(len(periods))
    w = 0.38
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12.5, 7.5), sharex=True)

    ax1.bar(x - w / 2, l3["mean_net_r"].fillna(0.0), width=w, label="L3 (1H Break + BTC 4H Bull Long)", color="#2ca02c", alpha=0.88)
    ax1.bar(x + w / 2, s1["mean_net_r"].fillna(0.0), width=w, label="S1 (4H Break Reclaim Short, TP5R)", color="#d62728", alpha=0.88)
    ax1.axhline(0.0, color="black", linewidth=0.9)
    ax1.set_ylabel("Mean Net R per Trade (OKX Lv1 Fees)")
    ax1.set_title("Phase 1 Yearly / Half-Year Attribution (632-Coin 5m NautilusTrader)")
    ax1.legend(loc="upper right")

    ax2.bar(x - w / 2, l3["n_sig"].fillna(0.0), width=w, label="L3 Trade Count", color="#2ca02c", alpha=0.65)
    ax2.bar(x + w / 2, s1["n_sig"].fillna(0.0), width=w, label="S1 Trade Count", color="#d62728", alpha=0.65)
    ax2.set_ylabel("Independent Signal Count")
    ax2.set_xticks(x)
    ax2.set_xticklabels(periods, rotation=20, ha="right")
    ax2.legend(loc="upper left")

    fig.tight_layout()
    fig.savefig(FIG_DIR / "fig2_yearly_attribution.png", dpi=160)
    plt.close(fig)


def plot_stress_and_controls() -> None:
    ind = pd.read_csv(HERE / "independent_summary_632_5m.csv")
    sub = ind[(ind["subset"] == "ALL_632") & (ind["exit_arm"].isin(["L3_h1_cloud_240h", "S1_tp5r_336h"])) & (ind["path_mode"].isin(["NA_NO_TP", "OHLC"]))]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.5, 5.5))

    # Left: Signal vs Control Mean Net R in IS vs OOS
    labels = ["L3 IS", "L3 OOS", "S1 IS", "S1 OOS"]
    sig_v, cu_v, cb_v = [], [], []
    for scen, sp in [
        ("L3_1h_break_btc_bull_long", "IS"),
        ("L3_1h_break_btc_bull_long", "OOS"),
        ("S1_4h_break_reclaim_short", "IS"),
        ("S1_4h_break_reclaim_short", "OOS"),
    ]:
        row = sub[(sub["scenario"] == scen) & (sub["split"] == sp)]
        sig_v.append(float(row["mean_net_r"].iloc[0]) if len(row) else 0.0)
        cu_v.append(float(row["ctrl_uncond_mean_r"].iloc[0]) if len(row) else 0.0)
        cb_v.append(float(row["ctrl_btcbull_mean_r"].iloc[0]) if len(row) and pd.notna(row["ctrl_btcbull_mean_r"].iloc[0]) else np.nan)

    x = np.arange(len(labels))
    w = 0.26
    ax1.bar(x - w, sig_v, width=w, label="Signal", color="#1f77b4")
    ax1.bar(x, cu_v, width=w, label="1:2 Uncond Control", color="#7f7f7f")
    cb_clean = [0.0 if np.isnan(v) else v for v in cb_v]
    ax1.bar(x[:2] + w, cb_clean[:2], width=w, label="1:2 BTC-4H-Bull Control (L3)", color="#ff7f0e")
    ax1.axhline(0.0, color="black", linewidth=0.9)
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels)
    ax1.set_ylabel("Mean Net R (OKX Lv1 Fees)")
    ax1.set_title("Signal vs 1:2 Matched Controls (632-Coin 5m)")
    ax1.legend(fontsize=8.5)

    # Right: Friction stress on Equal-Risk 1.2% Strict (IS vs OOS Final Equity from 1000U)
    port = pd.read_csv(HERE / "portfolio_mtm_audit.csv")
    p12 = port[(port["portfolio"] == "L3S1_frozen_risk1.2%_strict") & (port["split"].isin(["IS", "OOS"]))]
    stresses = [
        ("S0_okx_fee_only_0bp", "Fee Only\n(0bp slip)"),
        ("S1_slip10bp_0fund", "10bp Slip\n(0 fund)"),
        ("S2_slip15bp_consFund_L1_S0.5", "15bp Slip\n+L1/S0.5bp"),
        ("S3_slip15bp_extFund_L3_S3", "15bp Slip\n+L3/S3bp"),
        ("S4_slip10bp_shortSqueeze_L1_S5", "10bp Slip\n+L1/S5bp"),
        ("S5_slip10bp_realFundingHybrid", "10bp Slip\n+Real Fund"),
    ]
    xs = np.arange(len(stresses))
    is_m = [float(p12[(p12["stress"] == s) & (p12["split"] == "IS")]["mult"].iloc[0]) if len(p12[(p12["stress"] == s) & (p12["split"] == "IS")]) else 1.0 for s, _ in stresses]
    oos_m = [float(p12[(p12["stress"] == s) & (p12["split"] == "OOS")]["mult"].iloc[0]) if len(p12[(p12["stress"] == s) & (p12["split"] == "OOS")]) else 1.0 for s, _ in stresses]
    w2 = 0.36
    ax2.bar(xs - w2 / 2, is_m, width=w2, label="IS Multiple (from 1000U)", color="#2ca02c")
    ax2.bar(xs + w2 / 2, oos_m, width=w2, label="Sealed OOS Multiple (from 1000U)", color="#d62728")
    ax2.axhline(1.0, color="black", linestyle="--", linewidth=0.9)
    ax2.set_xticks(xs)
    ax2.set_xticklabels([lbl for _, lbl in stresses], fontsize=8)
    ax2.set_ylabel("Terminal Equity Multiple (1.0x = Breakeven)")
    ax2.set_title("Slippage & Funding Stress (Equal-Risk 1.2% Strict Margin)")
    ax2.legend(fontsize=8.5)

    fig.tight_layout()
    fig.savefig(FIG_DIR / "fig3_controls_and_friction_stress.png", dpi=160)
    plt.close(fig)


def plot_680_debias() -> None:
    db = pd.read_csv(HERE / "debias_680_vs_632_summary.csv")
    sub = db[(db["split"] == "FULL") & (db["exit_arm"].isin(["L3_h1_cloud_240h", "S1_tp5r_336h"])) & (db["path_mode"].isin(["NA_NO_TP", "OHLC"]))]
    cohorts = ["main632_1H", "delisted29_1H", "new2026_19_1H", "ALL_680_1H"]
    l3_r = [float(sub[(sub["cohort"] == c) & (sub["scenario"] == "L3_1h_break_btc_bull_long")]["mean_net_r"].iloc[0]) if len(sub[(sub["cohort"] == c) & (sub["scenario"] == "L3_1h_break_btc_bull_long")]) else 0.0 for c in cohorts]
    s1_r = [float(sub[(sub["cohort"] == c) & (sub["scenario"] == "S1_4h_break_reclaim_short")]["mean_net_r"].iloc[0]) if len(sub[(sub["cohort"] == c) & (sub["scenario"] == "S1_4h_break_reclaim_short")]) else 0.0 for c in cohorts]

    x = np.arange(len(cohorts))
    w = 0.35
    fig, ax = plt.subplots(figsize=(9.5, 4.8))
    ax.bar(x - w / 2, l3_r, width=w, label="L3 (240h 1H Cloud Exit)", color="#2ca02c")
    ax.bar(x + w / 2, s1_r, width=w, label="S1 (TP 5R Short)", color="#d62728")
    ax.axhline(0.0, color="black", linewidth=0.9)
    ax.set_xticks(x)
    ax.set_xticklabels(["Main 632 (1H)", "Early Delisted 29 (1H)", "New 2026 19 (1H)", "Complete 680 (1H)"])
    ax.set_ylabel("Full-Period Mean Net R (OKX Lv1 Fees)")
    ax.set_title("Phase 1 Survivor-Bias Sensitivity Audit: 632 vs 29 Early Delisted vs 19 New vs Full 680")
    ax.legend()

    fig.tight_layout()
    fig.savefig(FIG_DIR / "fig4_632_vs_680_debias.png", dpi=160)
    plt.close(fig)


def main() -> int:
    plot_equity_and_mtm()
    plot_yearly_attribution()
    plot_stress_and_controls()
    plot_680_debias()
    print(f"Saved 4 Phase 1 figures to {FIG_DIR}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
