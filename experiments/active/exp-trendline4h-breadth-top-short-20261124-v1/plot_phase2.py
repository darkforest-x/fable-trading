"""Generate key audit figures for Phase 2 (4H Breadth Top Short 6-year study).

Run with:
  /Users/zhangzc/.local/bin/vectorbt-python experiments/active/exp-trendline4h-breadth-top-short-20261124-v1/plot_phase2.py
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SHARED = ROOT / "experiments/active/exp-trendline4h-fullmarket-20261124-shared"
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


def plot_breadth_timeline() -> None:
    panel = pd.read_parquet(SHARED / "breadth_4h_panel_main632.parquet")
    panel = panel[(panel["confirmed_ms"] >= 1583020800000) & (panel["confirmed_ms"] < 1793232000000)].copy()
    dt = pd.to_datetime(panel["confirmed_ms"], unit="ms", utc=True)

    ev_df = pd.read_csv(HERE / "events_and_controls_632.csv")
    locked = json.loads((HERE / "locked_rules.json").read_text())["rules"]
    r1 = locked[0]
    r1_sigs = ev_df[(ev_df["rule_id"] == r1["rule_id"]) & (ev_df["kind"] == "signal")]
    r1_dt = pd.to_datetime(r1_sigs["event_ms"], unit="ms", utc=True)

    fig, (ax1, ax2, ax3) = plt.subplots(3, 1, figsize=(13.5, 9.5), sharex=True, gridspec_kw={"height_ratios": [1.6, 1.3, 1.1]})
    ax1.plot(dt, panel["btc_4h_close"], color="#1f77b4", linewidth=1.2, label="BTC 4H Close (USDT)")
    for t in r1_dt:
        ax1.axvline(t, color="#d62728", alpha=0.22, linewidth=0.9)
    ax1.axvline(OOS_START_DT, color="#111111", linestyle=":", linewidth=1.6, label="Sealed OOS Start (2025-07-01)")
    ax1.set_yscale("log")
    ax1.set_ylabel("BTC Price (log)")
    ax1.set_title(f"Phase 2: 6-Year 4H Resistance Breadth Timeline & {r1['rule_id']} Triggers ({r1['event_type']} {r1['metric']}>={r1['threshold']})")
    ax1.legend(loc="upper left")

    ev_col = f"pct_lined_{r1['event_type']}"
    ax2.plot(dt, panel[ev_col] * 100.0, color="#ff7f0e", linewidth=0.9, label=f"pct_lined_{r1['event_type']} (%)")
    ax2.axhline(r1["threshold"] * 100.0, color="#d62728", linestyle="--", linewidth=1.2, label=f"Locked IS Threshold ({r1['threshold']*100:.1f}%)")
    ax2.axvline(OOS_START_DT, color="#111111", linestyle=":", linewidth=1.6)
    ax2.set_ylabel("% of Lined Coins")
    ax2.legend(loc="upper left")

    ax3.plot(dt, panel["n_active_coins"], color="#2ca02c", linewidth=1.2, label="Active Coins (Main 632)")
    ax3.plot(dt, panel["n_lined_coins"], color="#9467bd", linewidth=1.2, label="Coins with Active 4H Resistance Line")
    ax3.axvline(OOS_START_DT, color="#111111", linestyle=":", linewidth=1.6)
    ax3.set_ylabel("Universe Breadth Count")
    ax3.set_xlabel("UTC Time (IS: 2020-03 ~ 2025-06 | Sealed OOS: 2025-07 ~ 2026-10-27)")
    ax3.legend(loc="upper left")

    fig.tight_layout()
    fig.savefig(FIG_DIR / "fig1_breadth_timeline_6yr.png", dpi=160)
    plt.close(fig)


def plot_is_vbt_heatmap() -> None:
    grid = pd.read_csv(HERE / "is_vbt_scan_grid.csv")
    # Visualize pct_lined level across (event_type x threshold) vs hold_h (at sl=12%)
    sub = grid[(grid["metric"] == "pct_lined") & (grid["shape"] == "level") & (np.isclose(grid["sl_pct"], 0.12))]
    fig, axes = plt.subplots(1, 3, figsize=(14, 4.5), sharey=True)
    for ax, ev in zip(axes, ["touch", "break_close", "contact"]):
        piv = sub[sub["event_type"] == ev].pivot_table(index="threshold", columns="hold_h", values="composite_is_ret_pct", aggfunc="mean")
        if piv.empty:
            ax.set_title(f"{ev} (empty)")
            continue
        ax.imshow(piv.to_numpy(float), cmap="RdYlGn", vmin=-3.0, vmax=3.0, aspect="auto")
        ax.set_xticks(range(len(piv.columns)))
        ax.set_xticklabels([f"{int(c)}h" for c in piv.columns])
        ax.set_yticks(range(len(piv.index)))
        ax.set_yticklabels([f"{r*100:.0f}%" for r in piv.index])
        ax.set_title(f"IS VectorBT: {ev} (pct_lined, SL=12%)")
        ax.set_xlabel("Hold Horizon")
        for i in range(piv.shape[0]):
            for j in range(piv.shape[1]):
                val = piv.iat[i, j]
                if pd.notna(val):
                    ax.text(j, i, f"{val:+.2f}%", ha="center", va="center", fontsize=8.5, color="black")
    axes[0].set_ylabel("Threshold (% of Lined Coins)")
    fig.suptitle("Phase 2A (STRICTLY IS-ONLY): VectorBT 1.2.0 Short Composite Mean Return (%)", y=1.02)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "fig2_is_vbt_heatmap.png", dpi=160, bbox_inches="tight")
    plt.close(fig)


def plot_blind_oos_targets_vs_controls() -> None:
    summ = pd.read_csv(HERE / "phase2_summary_table.csv")
    s632 = summ[summ["cohort"] == "main632_5m"]
    rules_ids = sorted(s632["rule_id"].unique())
    targets = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "TOUCHED_ALTS_EW", "ALL_ALTS_EW"]

    fig, axes = plt.subplots(len(rules_ids), 2, figsize=(14, 4.2 * len(rules_ids)), sharey=True)
    if len(rules_ids) == 1:
        axes = np.array([axes])

    x = np.arange(len(targets))
    w = 0.26
    for row_i, rid in enumerate(rules_ids):
        for col_j, sp in enumerate(("IS", "OOS")):
            ax = axes[row_i, col_j]
            sub = s632[(s632["rule_id"] == rid) & (s632["split"] == sp)].set_index("target").reindex(targets)
            ax.bar(x - w, sub["sig_mean_ret_0slip_pct"].fillna(0.0), width=w, label="Breadth Top Signal", color="#d62728")
            ax.bar(x, sub["rand_mean_ret_0slip_pct"].fillna(0.0), width=w, label="1:5 Random Short", color="#7f7f7f")
            ax.bar(x + w, sub["surge_mean_ret_0slip_pct"].fillna(0.0), width=w, label="1:3 Surge Control", color="#1f77b4")
            ax.axhline(0.0, color="black", linewidth=0.9)
            ax.set_xticks(x)
            ax.set_xticklabels(["BTC", "ETH", "SOL", "Touched\nAlts", "All\nAlts"], fontsize=9)
            n_ev = int(sub["n_sig_events"].dropna().iloc[0]) if sub["n_sig_events"].notna().any() else 0
            ax.set_title(f"{rid} — {sp} (N={n_ev} episodes)")
            if col_j == 0:
                ax.set_ylabel("Mean Short Return % (OKX Lv1)")
            if row_i == 0 and col_j == 1:
                ax.legend(fontsize=8.5, loc="upper right")

    fig.suptitle("Phase 2B (NautilusTrader 1.231.0 5m): Breadth Top Short vs Random & Surge-Matched Controls", y=1.01)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "fig3_oos_blind_targets_vs_controls.png", dpi=160, bbox_inches="tight")
    plt.close(fig)


def plot_ci_and_680_debias() -> None:
    summ = pd.read_csv(HERE / "phase2_summary_table.csv")
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.5, 5.2))

    # Left: Excess vs Surge-Control (with 95% Bootstrap CI) in Sealed OOS (main632_5m)
    oos = summ[(summ["cohort"] == "main632_5m") & (summ["split"] == "OOS") & (summ["target"].isin(["MAJORS_EW", "TOUCHED_ALTS_EW", "ALL_ALTS_EW"]))]
    short_t = {"MAJORS_EW": "Majors", "TOUCHED_ALTS_EW": "Touched", "ALL_ALTS_EW": "AllAlts"}
    labels = [f"{r.rule_id.split('_')[0]}\n{short_t[r.target]}" for r in oos.itertuples(index=False)]
    vals = oos["excess_vs_surge_pct"].to_numpy(float)
    lo = oos["excess_vs_surge_ci95_lo"].to_numpy(float)
    hi = oos["excess_vs_surge_ci95_hi"].to_numpy(float)
    yerr = np.vstack([np.maximum(0.0, vals - lo), np.maximum(0.0, hi - vals)])
    x = np.arange(len(labels))
    ax1.errorbar(x, vals, yerr=yerr, fmt="o", color="#d62728", ecolor="#555555", elinewidth=1.4, capsize=4)
    ax1.axhline(0.0, color="black", linestyle="--", linewidth=0.9)
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, fontsize=8.5)
    ax1.set_ylabel("Excess Short Return vs Surge Control (%, 95% CI)")
    ax1.set_title("Sealed OOS Alpha Over Ordinary Surge Days (632-Coin 5m)")

    # Right: FULL-period 632 (5m) vs 680 (1H, incl. 29 delisted + 19 new) on ALL_ALTS_EW & TOUCHED_ALTS_EW
    full = summ[(summ["split"] == "FULL") & (summ["target"].isin(["TOUCHED_ALTS_EW", "ALL_ALTS_EW"]))]
    pairs = [(r, t) for r in sorted(full["rule_id"].unique()) for t in ["TOUCHED_ALTS_EW", "ALL_ALTS_EW"]]
    xp = np.arange(len(pairs))
    w = 0.36
    v632 = [float(full[(full["cohort"] == "main632_5m") & (full["rule_id"] == r) & (full["target"] == t)]["sig_mean_ret_0slip_pct"].iloc[0]) if len(full[(full["cohort"] == "main632_5m") & (full["rule_id"] == r) & (full["target"] == t)]) else 0.0 for r, t in pairs]
    v680 = [float(full[(full["cohort"] == "all680_1h") & (full["rule_id"] == r) & (full["target"] == t)]["sig_mean_ret_0slip_pct"].iloc[0]) if len(full[(full["cohort"] == "all680_1h") & (full["rule_id"] == r) & (full["target"] == t)]) else 0.0 for r, t in pairs]
    ax2.bar(xp - w / 2, v632, width=w, label="Main 632 (5m)", color="#1f77b4")
    ax2.bar(xp + w / 2, v680, width=w, label="Full 680 incl. 29 Delisted (1H)", color="#2ca02c")
    ax2.axhline(0.0, color="black", linewidth=0.9)
    ax2.set_xticks(xp)
    ax2.set_xticklabels([f"{r.split('_')[0]}\n{t.replace('_EW', '')}" for r, t in pairs], fontsize=8.5)
    ax2.set_ylabel("Full-Period Mean Short Return (%)")
    ax2.set_title("Survivor-Bias Sensitivity: Main 632 (5m) vs Complete 680 (1H)")
    ax2.legend(fontsize=8.5)

    fig.tight_layout()
    fig.savefig(FIG_DIR / "fig4_surge_ci_and_680_debias.png", dpi=160)
    plt.close(fig)


def main() -> int:
    plot_breadth_timeline()
    plot_is_vbt_heatmap()
    plot_blind_oos_targets_vs_controls()
    plot_ci_and_680_debias()
    print(f"Saved 4 Phase 2 figures to {FIG_DIR}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
