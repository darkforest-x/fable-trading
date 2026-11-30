"""Step 4: Plot 4-panel Chinese overview for exp-trendline4h-touch-cloudflip-short-20261125-v1."""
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
    ind = pd.read_csv(HERE / "oos_blind_independent_summary.csv")
    yr = pd.read_csv(HERE / "yearly_attribution.csv")
    curves = json.loads((HERE / "portfolio_curves_r15.json").read_text())
    ro = pd.read_parquet(HERE / "oos_nautilus_results.parquet")

    fig, axes = plt.subplots(2, 2, figsize=(15.5, 10.5), dpi=160)
    fig.patch.set_facecolor("#0f1419")
    for ax in axes.flat:
        ax.set_facecolor("#161d24")
        ax.tick_params(colors="#d0d7de", labelsize=9.5)
        for sp in ax.spines.values():
            sp.set_color("#30363d")
        ax.grid(True, color="#26303a", alpha=0.6, linewidth=0.7)

    # Panel 1: IS vs Virgin Sealed OOS mean_r_0slip across all 5 locked rules
    ax1 = axes[0, 0]
    rules = [
        ("S0_1h_base", "S0 1H原版\n(277/311笔)"),
        ("S1_1h_cohort_ge3", "S1 1H≥3币共振\n(91/169笔)"),
        ("S2_1h_wait_ge4h", "S2 1H磨≥4h\n(257/291笔)"),
        ("S3_1h_btc30d_le15", "S3 避BTC狂牛\n(252/299笔)"),
        ("S4_15m_base", "S4 15m原版\n(804/861笔)"),
    ]
    x = np.arange(len(rules))
    w = 0.36
    is_v = [float(ind[(ind["rule_id"] == r) & (ind["split"] == "IS")]["mean_r_0slip"].iat[0]) for r, _ in rules]
    oos_v = [float(ind[(ind["rule_id"] == r) & (ind["split"] == "OOS")]["mean_r_0slip"].iat[0]) for r, _ in rules]
    b1 = ax1.bar(x - w / 2, is_v, width=w, color="#2ecc71", alpha=0.9, label="前5年 IS (2020–2025.06)")
    b2 = ax1.bar(x + w / 2, oos_v, width=w, color="#f85149", alpha=0.9, label="处女封印 OOS (2025.07–2026.10)")
    for bar, v in zip(b1, is_v):
        ax1.text(bar.get_x() + bar.get_width() / 2, v + 0.012, f"{v:+.2f}R", ha="center", va="bottom", color="#2ecc71", fontsize=8.3, fontweight="bold")
    for bar, v in zip(b2, oos_v):
        ax1.text(bar.get_x() + bar.get_width() / 2, v - 0.032, f"{v:+.2f}R", ha="center", va="bottom", color="#ff7b72", fontsize=8.3, fontweight="bold")
    ax1.axhline(0, color="#8b949e", lw=1.0)
    ax1.set_xticks(x)
    ax1.set_xticklabels([lbl for _, lbl in rules], fontsize=8.5)
    ax1.set_ylim(-0.30, 0.48)
    ax1.set_title("① 前5年(IS) vs 处女盲测(OOS)：5套锁定方案全线雪崩", color="#f0f6fc", fontsize=11.5, fontweight="bold", pad=10)
    ax1.set_ylabel("笔均净收益 (R，OKX实费 0滑点)", color="#c9d1d9", fontsize=9.5)
    ax1.legend(loc="upper right", fontsize=8.3, facecolor="#0f1419", edgecolor="#30363d", labelcolor="#e6edf3")

    # Panel 2: 6-year portfolio equity curves (1.5% risk/trade, 6 slots, 0bp slip)
    ax2 = axes[0, 1]
    for key, lbl, col, lw, ls in [
        ("S1_1h_cohort_ge3_r15_s0", "S1 1H≥3币共振 (IS飙升→OOS暴跌)", "#58a6ff", 2.3, "-"),
        ("S0_1h_base_r15_s0", "S0 1H原版 (6年1000U→773U, DD 66%)", "#f0b90b", 2.0, "-"),
        ("S0_1h_base_r15_s10", "S0 1H原版+10bp滑点 (1000U→553U)", "#ff7b72", 1.8, "--"),
    ]:
        if key in curves:
            pts = curves[key]["curve"]
            xs = pd.to_datetime([p["ts_ms"] for p in pts], unit="ms", utc=True)
            ys = [p["eq_u"] for p in pts]
            ax2.plot(xs, ys, color=col, lw=lw, ls=ls, label=lbl)
    ax2.axvline(pd.Timestamp("2025-07-01", tz="UTC"), color="#d2a8ff", lw=1.4, ls="--")
    ax2.text(pd.Timestamp("2025-07-15", tz="UTC"), 1750, "处女OOS盲测→", color="#d2a8ff", fontsize=8.8)
    ax2.axhline(1000, color="#6e7681", lw=0.9)
    ax2.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax2.set_title("② 6年多槽真实资金曲线（每笔1.5%风险，1000U起步）", color="#f0f6fc", fontsize=11.5, fontweight="bold", pad=10)
    ax2.set_ylabel("账户净值 (USDT)", color="#c9d1d9", fontsize=9.5)
    ax2.legend(loc="upper left", fontsize=8.2, facecolor="#0f1419", edgecolor="#30363d", labelcolor="#e6edf3")

    # Panel 3: Yearly Sum R attribution (2020..2026) for S0 and S1
    ax3 = axes[1, 0]
    yrs = [2020, 2021, 2022, 2023, 2024, 2025, 2026]
    xy = np.arange(len(yrs))
    for k_i, (rid, lbl, col) in enumerate([
        ("S0_1h_base", "S0 1H原版年度总R", "#f0b90b"),
        ("S1_1h_cohort_ge3", "S1 1H≥3币共振年度总R", "#58a6ff"),
    ]):
        sub = yr[yr["rule_id"] == rid].set_index("year")
        vals = [float(sub.loc[y, "sum_r_0slip"]) if y in sub.index else 0.0 for y in yrs]
        bars = ax3.bar(xy + (k_i - 0.5) * 0.36, vals, width=0.36, color=col, alpha=0.9, label=lbl)
        for bar, v in zip(bars, vals):
            if abs(v) > 0.1:
                yt = v + 1.5 if v >= 0 else v - 4.8
                ax3.text(bar.get_x() + bar.get_width() / 2, yt, f"{v:+.0f}R", ha="center", va="bottom", color=col, fontsize=8.0, fontweight="bold")
    ax3.axhline(0, color="#8b949e", lw=1.0)
    ax3.set_xticks(xy)
    ax3.set_xticklabels([str(y) for y in yrs], fontsize=9.5)
    ax3.set_ylim(-55, 36)
    ax3.set_title("③ 2020–2026 年度总 R 拆解：2023–2024 蜜月，2026 狂亏", color="#f0f6fc", fontsize=11.5, fontweight="bold", pad=10)
    ax3.set_ylabel("当年累计净 R (0滑点)", color="#c9d1d9", fontsize=9.5)
    ax3.legend(loc="lower left", fontsize=8.3, facecolor="#0f1419", edgecolor="#30363d", labelcolor="#e6edf3")

    # Panel 4: OOS Autopsy — Signal vs Random vs Plain CloudFlip (why touching 4H line hurt!)
    ax4 = axes[1, 1]
    ro1h = ro[ro["tf"] == "1h"]
    cats = [
        ("signal", "碰4H压力线后再1H翻红空\n(本策略，311笔)", "#f85149"),
        ("random_ctrl", "同币同时段随机空单\n(基准对照，622笔)", "#8b949e"),
        ("cloudflip_ctrl", "不看压力线·普通1H翻红空\n(纯云带对照，622笔)", "#2ecc71"),
    ]
    xc = np.arange(len(cats))
    means = [float(ro1h[ro1h["kind"] == k]["net_r_0slip"].mean()) for k, _, _ in cats]
    wins = [float((ro1h[ro1h["kind"] == k]["net_r_0slip"] > 0).mean() * 100.0) for k, _, _ in cats]
    bars = ax4.bar(xc, means, width=0.52, color=[c for _, _, c in cats], alpha=0.92)
    for bar, m_v, w_v in zip(bars, means, wins):
        yt = m_v + 0.012 if m_v >= 0 else m_v - 0.042
        ax4.text(
            bar.get_x() + bar.get_width() / 2, yt,
            f"{m_v:+.3f}R\n(胜率{w_v:.1f}%)",
            ha="center", va="bottom", color="#f0f6fc", fontsize=9.0, fontweight="bold",
        )
    ax4.axhline(0, color="#8b949e", lw=1.0)
    ax4.set_xticks(xc)
    ax4.set_xticklabels([lbl for _, lbl, _ in cats], fontsize=8.8)
    ax4.set_ylim(-0.29, 0.17)
    ax4.set_title("④ OOS 致命病因：在刚冲线的强势币上空，反输普通1H翻红 -0.29R", color="#f0f6fc", fontsize=11.2, fontweight="bold", pad=10)
    ax4.set_ylabel("OOS 笔均净收益 (R)", color="#c9d1d9", fontsize=9.5)

    fig.suptitle(
        "4H压力线碰线受阻 → 15m/1H云带翻红右侧做空 · 处女封印 OOS 盲测总图（632加密币 · Nautilus 5m）",
        color="#ffffff", fontsize=13.5, fontweight="bold", y=0.985,
    )
    plt.tight_layout(rect=[0, 0, 1, 0.96])
    out_png = FIG_DIR / "fig_touch_cloudflip_is_vs_oos.png"
    fig.savefig(out_png, facecolor=fig.get_facecolor())
    plt.close(fig)

    if ART_DIR.exists():
        shutil.copy2(out_png, ART_DIR / "touch_cloudflip_is_vs_oos.png")
    print("Saved figure:", out_png)


if __name__ == "__main__":
    main()
