"""Step 4: Plot 4-panel Chinese overview for exp-breadth-alarm-then-1h-break-long-20261126-v1."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
FIG_DIR = HERE / "figures"
FIG_DIR.mkdir(exist_ok=True)
ART_DIR = Path("/Users/zhangzc/.gemini/antigravity/brain/48cdd6df-8de7-4bc2-8b1a-c5834d0cdcc9")

plt.rcParams["font.sans-serif"] = ["PingFang SC", "Heiti SC", "STHeiti", "Arial Unicode MS", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False


def main() -> None:
    gdf = pd.read_csv(HERE / "is_alarm_tier_window_grid.csv")
    port = pd.read_csv(HERE / "oos_blind_portfolio_mtm_audit.csv")
    curves = json.loads((HERE / "portfolio_curves_r10.json").read_text())

    fig, axes = plt.subplots(2, 2, figsize=(15.5, 10.5), dpi=160)
    fig.patch.set_facecolor("#0f1419")
    for ax in axes.flat:
        ax.set_facecolor("#161d24")
        ax.tick_params(colors="#d0d7de", labelsize=9.5)
        for sp in ax.spines.values():
            sp.set_color("#30363d")
        ax.grid(True, color="#26303a", alpha=0.6, linewidth=0.7)

    # Panel 1: IS Post-Alarm Window Rhythm (24h dead-cat bounce vs 72h-144h sweet spot)
    ax1 = axes[0, 0]
    wins = [24, 48, 72, 144]
    for tier, lbl, col, mk in [
        ("abs40", "手机同款急跌报警 (≥40币)", "#2ecc71", "o"),
        ("abs50q", "live-breadth静默大报警 (≥50币+0新增)", "#58a6ff", "s"),
        ("pct15", "占比≥15%严重急跌大报警", "#f0b90b", "^"),
        ("pct12q", "占比≥12%静默报警", "#d2a8ff", "D"),
    ]:
        sub = gdf[gdf["tier"] == tier].set_index("win_h")
        vals = [float(sub.loc[w, "mean_r0"]) for w in wins]
        ax1.plot(wins, vals, color=col, lw=2.2, marker=mk, ms=6, label=lbl)
    ax1.axhline(0.068, color="#8b949e", lw=1.4, ls="--", label="无报警普通1H突破基线 (+0.068R)")
    ax1.axhline(0, color="#6e7681", lw=0.9)
    ax1.axvspan(18, 30, color="#f85149", alpha=0.14)
    ax1.text(24, -0.21, "头24h死猫跳\n6档全亏!", ha="center", color="#ff7b72", fontsize=8.5, fontweight="bold")
    ax1.set_xticks(wins)
    ax1.set_xticklabels(["≤24h", "≤48h", "≤72h", "≤144h"])
    ax1.set_ylim(-0.24, 0.25)
    ax1.set_title("① 前5年(IS)节奏：报警头24h抢突破全亏，72h–144h显著反超", color="#f0f6fc", fontsize=11.3, fontweight="bold", pad=10)
    ax1.set_ylabel("笔均净收益 (R，0滑点)", color="#c9d1d9", fontsize=9.5)
    ax1.legend(loc="lower right", fontsize=8.0, facecolor="#0f1419", edgecolor="#30363d", labelcolor="#e6edf3")

    # Panel 2: Virgin OOS 1000U Real Account Comparison (1.5%_burst2, 0bp & 10bp slip)
    ax2 = axes[0, 1]
    oos_p = port[(port["split"] == "OOS") & (port["cfg"] == "1.5%_burst2")]
    arms_p2 = [
        ("B3_abs40_72h_btc4h_bull", "B3 三步共振\n(手机报警+BTC绿云)"),
        ("B4_pct15_72h_btc4h_bull", "B4 三步共振\n(≥15%报警+BTC绿云)"),
        ("B5_pct10_144h_btc4h_bull", "B5 宽共振\n(≥10%报警144h)"),
        ("B0_L3_no_alarm", "对照：无报警\n普通L3突破"),
        ("B1_abs40_72h_raw", "对照：纯报警\n不看BTC绿云"),
    ]
    x2 = np.arange(len(arms_p2))
    v0 = [float(oos_p[(oos_p["rule_id"] == a) & (oos_p["slip_bp"] == 0.0)]["final_u"].iat[0]) for a, _ in arms_p2]
    v10 = [float(oos_p[(oos_p["rule_id"] == a) & (oos_p["slip_bp"] == 10.0)]["final_u"].iat[0]) for a, _ in arms_p2]
    w2 = 0.36
    b1 = ax2.bar(x2 - w2 / 2, v0, width=w2, color=["#2ecc71" if v >= 1000 else "#f85149" for v in v0], alpha=0.92, label="OOS 期末(0bp滑点, 1000U起)")
    b2 = ax2.bar(x2 + w2 / 2, v10, width=w2, color=["#58a6ff" if v >= 1000 else "#8b949e" for v in v10], alpha=0.88, label="OOS 期末(10bp滑点, 1000U起)")
    ax2.axhline(1000, color="#f0b90b", lw=1.4, ls="--", label="本金线 1000U")
    for bar, v in zip(b1, v0):
        ax2.text(bar.get_x() + bar.get_width() / 2, v + 22, f"{v:.0f}U", ha="center", va="bottom", color="#f0f6fc", fontsize=8.2, fontweight="bold")
    for bar, v in zip(b2, v10):
        ax2.text(bar.get_x() + bar.get_width() / 2, v + 22, f"{v:.0f}U", ha="center", va="bottom", color="#c9d1d9", fontsize=7.8)
    ax2.set_xticks(x2)
    ax2.set_xticklabels([lbl for _, lbl in arms_p2], fontsize=8.3)
    ax2.set_ylim(0, 1820)
    ax2.set_title("② 处女盲测(OOS 16个月)真实账户：B3/B4大赚，无报警L3与纯报警全亏", color="#f0f6fc", fontsize=11.0, fontweight="bold", pad=10)
    ax2.set_ylabel("1000U 期末净值 (每日限开2龙头)", color="#c9d1d9", fontsize=9.5)
    ax2.legend(loc="upper right", fontsize=8.0, facecolor="#0f1419", edgecolor="#30363d", labelcolor="#e6edf3")

    # Panel 3: 6-Year Equity Curve (1.0%_6slot, 0bp & 10bp slip) + exact 5m MTM DD note
    ax3 = axes[1, 0]
    for k, lbl, col, lw, ls in [
        ("B3_abs40_72h_btc4h_bull_r10_s0", "B3 三步共振 0滑点 (1000U→1824U, 5m DD 33.9% 达标)", "#2ecc71", 2.4, "-"),
        ("B3_abs40_72h_btc4h_bull_r10_s10", "B3 三步共振 10bp滑 (1000U→1527U, 5m DD 35.4%)", "#58a6ff", 2.0, "--"),
        ("B0_L3_no_alarm_r10_s10", "对照：无报警普通L3 10bp滑 (OOS回撤50.5%亏钱)", "#f0b90b", 1.6, ":"),
        ("B1_abs40_72h_raw_r10_s10", "对照：纯报警不看BTC绿云 10bp滑 (回撤83.6% 超限)", "#ff7b72", 1.5, ":"),
    ]:
        if k in curves:
            pts = curves[k]["curve"]
            xs = pd.to_datetime([p["ts_ms"] for p in pts], unit="ms", utc=True)
            ys = [p["eq_u"] for p in pts]
            ax3.plot(xs, ys, color=col, lw=lw, ls=ls, label=lbl)
    ax3.axvline(pd.Timestamp("2025-07-01", tz="UTC"), color="#d2a8ff", lw=1.4, ls="--")
    ax3.text(pd.Timestamp("2025-07-15", tz="UTC"), 2600, "处女OOS盲测→", color="#d2a8ff", fontsize=8.8)
    ax3.axhline(1000, color="#6e7681", lw=0.9)
    ax3.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax3.set_title("③ 6年真实资金曲线对比（每笔1%风险，6槽，流动性优先）", color="#f0f6fc", fontsize=11.3, fontweight="bold", pad=10)
    ax3.set_ylabel("账户净值 (USDT)", color="#c9d1d9", fontsize=9.5)
    ax3.legend(loc="upper left", fontsize=7.9, facecolor="#0f1419", edgecolor="#30363d", labelcolor="#e6edf3")

    # Panel 4: Exact 5m MTM Max Drawdown (OOS, 1.5%_burst2, 10bp slip) vs 35% redline
    ax4 = axes[1, 1]
    dd0 = [float(oos_p[(oos_p["rule_id"] == a) & (oos_p["slip_bp"] == 0.0)]["mtm_5m_worst_dd_pct"].iat[0]) for a, _ in arms_p2]
    dd10 = [float(oos_p[(oos_p["rule_id"] == a) & (oos_p["slip_bp"] == 10.0)]["mtm_5m_worst_dd_pct"].iat[0]) for a, _ in arms_p2]
    b3 = ax4.bar(x2 - w2 / 2, dd0, width=w2, color=["#2ecc71" if v <= 35 else "#f85149" for v in dd0], alpha=0.92, label="OOS 5m盘中最大回撤(0bp)")
    b4 = ax4.bar(x2 + w2 / 2, dd10, width=w2, color=["#58a6ff" if v <= 35 else "#8b949e" for v in dd10], alpha=0.88, label="OOS 5m盘中最大回撤(10bp)")
    ax4.axhline(35.0, color="#ff7b72", lw=1.8, ls="--", label="35% 回撤红线")
    for bar, v in zip(b3, dd0):
        ax4.text(bar.get_x() + bar.get_width() / 2, v + 1.5, f"{v:.1f}%", ha="center", va="bottom", color="#f0f6fc", fontsize=8.2, fontweight="bold")
    for bar, v in zip(b4, dd10):
        ax4.text(bar.get_x() + bar.get_width() / 2, v + 1.5, f"{v:.1f}%", ha="center", va="bottom", color="#c9d1d9", fontsize=7.8)
    ax4.set_xticks(x2)
    ax4.set_xticklabels([lbl for _, lbl in arms_p2], fontsize=8.3)
    ax4.set_ylim(0, 92)
    ax4.set_title("④ OOS 精确 5m 盘中最大回撤：仅 B3/B4 三步共振稳压 35% 红线", color="#f0f6fc", fontsize=11.0, fontweight="bold", pad=10)
    ax4.set_ylabel("OOS 最差 5m 盘中回撤 (%)", color="#c9d1d9", fontsize=9.5)
    ax4.legend(loc="upper left", fontsize=8.0, facecolor="#0f1419", edgecolor="#30363d", labelcolor="#e6edf3")

    fig.suptitle(
        "全局急跌报警 → 1H突破4H趋势线做多 · 处女封印 OOS 盲测总图（632币 · NautilusTrader 1.231.0）",
        color="#ffffff", fontsize=13.5, fontweight="bold", y=0.985,
    )
    plt.tight_layout(rect=[0, 0, 1, 0.96])
    out_png = FIG_DIR / "fig_alarm_then_break_oos.png"
    fig.savefig(out_png, facecolor=fig.get_facecolor())
    plt.close(fig)

    if ART_DIR.exists():
        shutil.copy2(out_png, ART_DIR / "alarm_then_break_oos.png")
    print("Saved figure:", out_png)


if __name__ == "__main__":
    main()
