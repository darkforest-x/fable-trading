"""Step 3: Plot intuitive Chinese checkup figure (4-panel) for R2_ratio_pulse ETHUSDT checkup."""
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
    path_df = pd.read_csv(HERE / "is_eth_path_4h_to_168h.csv")
    sum_df = pd.read_csv(HERE / "nautilus_checkup_summary.csv")
    yr_df = pd.read_csv(HERE / "nautilus_eth_yearly_ledger.csv")
    curves = json.loads((HERE / "eth_equity_curves.json").read_text())

    eth_full = sum_df[(sum_df["symbol"] == "ETHUSDT") & (sum_df["split"] == "FULL")].set_index("arm_id")

    fig, axes = plt.subplots(2, 2, figsize=(15.5, 10.5), dpi=160)
    fig.patch.set_facecolor("#0f1419")
    for ax in axes.flat:
        ax.set_facecolor("#161d24")
        ax.tick_params(colors="#d0d7de", labelsize=9.5)
        for sp in ax.spines.values():
            sp.set_color("#30363d")
        ax.grid(True, color="#26303a", alpha=0.6, linewidth=0.7)

    # Panel 1: IS 4h..168h short cumulative return path (Signal vs Random vs Surge)
    ax1 = axes[0, 0]
    ax1.plot(path_df["hold_h"], path_df["sig_mean_pct"], color="#2ecc71", lw=2.4, label="R2 信号空 ETH（56笔均值）")
    ax1.plot(path_df["hold_h"], path_df["surge_mean_pct"], color="#58a6ff", lw=1.8, ls="--", label="普通急涨日空 ETH（1:3对照）")
    ax1.plot(path_df["hold_h"], path_df["rand_mean_pct"], color="#8b949e", lw=1.6, ls=":", label="同期随机空 ETH（1:5对照）")
    ax1.fill_between(
        path_df["hold_h"], path_df["rand_mean_pct"], path_df["sig_mean_pct"],
        color="#2ecc71", alpha=0.14, label="相对随机超额收益带",
    )
    ax1.axhline(0, color="#6e7681", lw=1.0)
    ax1.axvline(48, color="#f0b90b", lw=1.0, ls="--", alpha=0.7)
    ax1.axvline(144, color="#ff7b72", lw=1.0, ls="--", alpha=0.7)
    ax1.set_ylim(-2.85, 1.35)
    ax1.text(50, 0.92, "48h 短线波峰\n+0.47%", color="#f0b90b", fontsize=8.5)
    ax1.text(110, 0.92, "144h(6天)\n超额+2.58%", color="#ff7b72", fontsize=8.5)
    ax1.set_title("① 前5年(IS) 卖压走势：空ETH持有 4h → 168h", color="#f0f6fc", fontsize=11.5, fontweight="bold", pad=10)
    ax1.set_xlabel("触发后持有小时数 (h)", color="#c9d1d9", fontsize=9.5)
    ax1.set_ylabel("平均净收益 (%)", color="#c9d1d9", fontsize=9.5)
    ax1.legend(loc="lower left", fontsize=8.3, facecolor="#0f1419", edgecolor="#30363d", labelcolor="#e6edf3")

    # Panel 2: 6-year 1000U 1x equity curves (Nautilus 5m, 10bp slip vs 0slip)
    ax2 = axes[0, 1]
    specs_p2 = [
        ("V2_gate_btc30d_le15", "V2 避开BTC月涨>15% (1000U→2562U)", "#2ecc71", 2.4, "-"),
        ("V3_gate_eth_weak_vs_btc", "V3 仅ETH跑输BTC时空 (1000U→2111U)", "#58a6ff", 2.4, "-"),
        ("V0_base_144h_sl20", "V0 原版无门控 (1000U→1374U)", "#f0b90b", 1.7, "--"),
        ("V0_okx_mirror_144h", "警示：直接用OKX252币触发 (1000U→453U)", "#ff7b72", 1.8, ":"),
    ]
    for arm_id, lbl, col, lw, ls in specs_p2:
        pts = curves[arm_id]["curve_0slip"]
        xs = pd.to_datetime([p["ts_ms"] for p in pts], unit="ms", utc=True)
        ys = [p["eq_u"] for p in pts]
        ax2.plot(xs, ys, color=col, lw=lw, ls=ls, label=lbl)
    ax2.axvline(pd.Timestamp("2025-07-01", tz="UTC"), color="#d2a8ff", lw=1.3, ls="--", alpha=0.85)
    ax2.text(pd.Timestamp("2025-07-15", tz="UTC"), 2400, "OOS 盲测期→", color="#d2a8ff", fontsize=8.8)
    ax2.axhline(1000, color="#6e7681", lw=0.9)
    ax2.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax2.set_title("② 6年真实 5m 撮合资金曲线（1000U起，1倍无杠杆，OKX实费）", color="#f0f6fc", fontsize=11.5, fontweight="bold", pad=10)
    ax2.set_ylabel("账户净值 (USDT)", color="#c9d1d9", fontsize=9.5)
    ax2.legend(loc="upper left", fontsize=8.2, facecolor="#0f1419", edgecolor="#30363d", labelcolor="#e6edf3")

    # Panel 3: Exact 5m intrabar MTM Max Drawdown vs 35% redline (0bp & 10bp slip)
    ax3 = axes[1, 0]
    arms_p3 = [
        ("V3_gate_eth_weak_vs_btc", "V3 ETH弱于BTC\n(48笔)"),
        ("V1_hold48h_sl20", "V1 短空48h\n(75笔)"),
        ("V2_gate_btc30d_le15", "V2 避BTC狂牛\n(61笔)"),
        ("V0_base_144h_sl20", "V0 原版6天\n(75笔)"),
        ("V3_okx_mirror_eth_weak", "OKX池 V3\n(39笔)"),
        ("V0_okx_mirror_144h", "OKX池 原版\n(59笔)"),
    ]
    x_pos = np.arange(len(arms_p3))
    dd0 = [float(eth_full.loc[a, "mtm5m_dd_0slip_pct"]) for a, _ in arms_p3]
    dd10 = [float(eth_full.loc[a, "mtm5m_dd_10slip_pct"]) for a, _ in arms_p3]
    w = 0.36
    b1 = ax3.bar(x_pos - w / 2, dd0, width=w, color=["#2ecc71" if v <= 35 else "#e3b341" if v <= 45 else "#f85149" for v in dd0], label="0bp滑点 5m盘中最大回撤")
    ax3.bar(x_pos + w / 2, dd10, width=w, color="#6e7681", alpha=0.85, label="10bp滑点 5m盘中最大回撤")
    ax3.axhline(35.0, color="#ff7b72", lw=1.8, ls="--", label="你的 35% 回撤红线")
    for bar, val in zip(b1, dd0):
        ax3.text(bar.get_x() + bar.get_width() / 2, val + 1.2, f"{val:.1f}%", ha="center", va="bottom", color="#f0f6fc", fontsize=8.3, fontweight="bold")
    ax3.set_xticks(x_pos)
    ax3.set_xticklabels([lbl for _, lbl in arms_p3], fontsize=8.5)
    ax3.set_ylim(0, max(dd10) + 12)
    ax3.set_title("③ 精确 5m 盘中最大回撤对比（唯一守住35%红线：V3）", color="#f0f6fc", fontsize=11.5, fontweight="bold", pad=10)
    ax3.set_ylabel("全6年最差盘中回撤 (%)", color="#c9d1d9", fontsize=9.5)
    ax3.legend(loc="upper left", fontsize=8.3, facecolor="#0f1419", edgecolor="#30363d", labelcolor="#e6edf3")

    # Panel 4: Yearly returns 2021..2026 (V0 vs V2 vs V3, 1x 0slip)
    ax4 = axes[1, 1]
    yrs = [2021, 2022, 2023, 2024, 2025, 2026]
    x_yr = np.arange(len(yrs))
    w_yr = 0.26
    for idx_k, (arm_id, lbl, col) in enumerate([
        ("V0_base_144h_sl20", "V0 原版无门控", "#f0b90b"),
        ("V2_gate_btc30d_le15", "V2 避BTC月涨>15%", "#2ecc71"),
        ("V3_gate_eth_weak_vs_btc", "V3 仅ETH弱于BTC", "#58a6ff"),
    ]):
        sub = yr_df[yr_df["arm_id"] == arm_id].set_index("year")
        vals = [float(sub.loc[y, "yr_ret_0slip_pct"]) if y in sub.index else 0.0 for y in yrs]
        bars = ax4.bar(x_yr + (idx_k - 1) * w_yr, vals, width=w_yr, color=col, alpha=0.9, label=lbl)
        for bar, v in zip(bars, vals):
            y_txt = v + 1.5 if v >= 0 else v - 4.2
            ax4.text(bar.get_x() + bar.get_width() / 2, y_txt, f"{v:+.0f}%", ha="center", va="bottom", color=col, fontsize=7.6, fontweight="bold")
    ax4.axhline(0, color="#8b949e", lw=1.0)
    ax4.set_xticks(x_yr)
    ax4.set_xticklabels([str(y) for y in yrs], fontsize=9.5)
    ax4.set_ylim(-30, 63)
    ax4.set_title("④ 2021–2026 逐年真实收益对比（1倍无杠杆，OKX实费）", color="#f0f6fc", fontsize=11.5, fontweight="bold", pad=10)
    ax4.set_ylabel("当年收益率 (%)", color="#c9d1d9", fontsize=9.5)
    ax4.legend(loc="upper right", fontsize=8.3, facecolor="#0f1419", edgecolor="#30363d", labelcolor="#e6edf3")

    fig.suptitle(
        "R2 压力线突发共振空 ETH 专项体检（NautilusTrader 1.231.0 · 632币5m · 2020-03~2026-10）",
        color="#ffffff", fontsize=14, fontweight="bold", y=0.985,
    )
    plt.tight_layout(rect=[0, 0, 1, 0.96])
    out_png = FIG_DIR / "fig_r2_eth_checkup_overview.png"
    fig.savefig(out_png, facecolor=fig.get_facecolor())
    plt.close(fig)

    if ART_DIR.exists():
        shutil.copy2(out_png, ART_DIR / "r2_eth_checkup_overview.png")
    print("Saved figure:", out_png)


if __name__ == "__main__":
    main()
