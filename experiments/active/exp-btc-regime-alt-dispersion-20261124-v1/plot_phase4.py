"""Generate 4 publication-quality Chinese figures for Phase 4 BTC Regime & Altcoin Dispersion Study.

Run with:
  /Users/zhangzc/.local/bin/vectorbt-python experiments/active/exp-btc-regime-alt-dispersion-20261124-v1/plot_phase4.py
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
    "font.sans-serif": ["Hiragino Sans GB", "Heiti SC", "Arial Unicode MS", "DejaVu Sans"],
    "axes.unicode_minus": False,
    "figure.facecolor": "white",
    "axes.facecolor": "#fafafa",
    "axes.grid": True,
    "grid.alpha": 0.35,
    "font.size": 10,
})


def plot_fig1_beta_asymmetry_and_dispersion() -> None:
    beta = pd.read_csv(HERE / "beta_asymmetry_census.csv")
    disp = pd.read_csv(HERE / "dispersion_by_regime.csv")

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.5, 6.2))

    # Left: Upside vs Downside Beta across regimes & turnover tiers (main632 FULL)
    items = [
        ("btc_4h_regime", "ALL", "ALL_ALTS", "全市场\n(632币)"),
        ("btc_4h_regime", "green_bull", "ALL_ALTS", "BTC绿云\n上行"),
        ("btc_4h_regime", "red_bear", "ALL_ALTS", "BTC红云\n下行"),
        ("btc_4h_regime", "low_vol_range", "ALL_ALTS", "BTC低波\n横盘"),
        ("stratification", "ALL", "LIQ_TOP25", "成交额\nTop25%"),
        ("stratification", "ALL", "LIQ_BOT25", "成交额\nBot25%"),
        ("stratification", "ALL", "BETA_LOW", "前置低\nBeta"),
        ("stratification", "ALL", "BETA_HIGH", "前置高\nBeta"),
    ]
    b_up, b_dn, lbls = [], [], []
    for axis, reg, bkt, lbl in items:
        r = beta[(beta["pool"] == "main632") & (beta["split"] == "FULL") & (beta["axis"] == axis) & (beta["regime"] == reg) & (beta["bucket"] == bkt)]
        b_up.append(float(r["beta_up"].iloc[0]) if len(r) else 0.0)
        b_dn.append(float(r["beta_dn"].iloc[0]) if len(r) else 0.0)
        lbls.append(lbl)

    x = np.arange(len(items))
    w = 0.36
    ax1.bar(x - w / 2, b_up, width=w, label="上行 Beta (BTC 4H > 0)", color="#2ca02c")
    ax1.bar(x + w / 2, b_dn, width=w, label="下行 Beta (BTC 4H < 0)", color="#d62728")
    ax1.axhline(1.0, color="black", linestyle="--", linewidth=0.9, alpha=0.7)
    for i, (u, d) in enumerate(zip(b_up, b_dn)):
        ax1.text(i, max(u, d) + 0.03, f"Δ={d - u:+.2f}", ha="center", va="bottom", fontsize=8, fontweight="bold")
    ax1.set_xticks(x)
    ax1.set_xticklabels(lbls, fontsize=8.5)
    ax1.set_ylabel("相对 BTC 条件 Beta (4H)")
    ax1.set_ylim(0, max(b_dn) * 1.18)
    ax1.set_title("山寨相对 BTC 上下行 Beta 非对称性（严格前置因果状态, 周聚类 p<0.001）")
    ax1.legend(loc="upper left", fontsize=9)

    # Right: Cross-sectional dispersion (4H IQR & 24H IQR) across BTC 4H regimes (632 vs 680)
    regs = ["low_vol_range", "red_bear", "green_bull", "shock_dump"]
    r_lbls = ["低波横盘", "红云下行", "绿云上行", "放量急跌冲击"]
    x2 = np.arange(len(regs))
    w2 = 0.22
    d632 = disp[(disp["pool"] == "main632") & (disp["split"] == "FULL")].set_index("btc_regime_4h").reindex(regs)
    d680 = disp[(disp["pool"] == "all680") & (disp["split"] == "FULL")].set_index("btc_regime_4h").reindex(regs)
    ax2.bar(x2 - 1.5 * w2, d632["cs_iqr_4h_pct"], width=w2, label="632币 4H IQR (%)", color="#1f77b4")
    ax2.bar(x2 - 0.5 * w2, d680["cs_iqr_4h_pct"], width=w2, label="680去偏 4H IQR (%)", color="#5da5da")
    ax2.bar(x2 + 0.5 * w2, d632["cs_iqr_24h_pct"], width=w2, label="632币 24H IQR (%)", color="#ff7f0e")
    ax2.bar(x2 + 1.5 * w2, d680["cs_iqr_24h_pct"], width=w2, label="680去偏 24H IQR (%)", color="#f1a340")
    ax2.set_xticks(x2)
    ax2.set_xticklabels(r_lbls)
    ax2.set_ylabel("横截面收益四分位距 IQR (%)")
    ax2.set_title("不同 BTC 因果状态下的全市场山寨横截面分散度（632 vs 680）")
    ax2.legend(fontsize=8.5)

    fig.suptitle("Phase 4 第一段：6年 BTC 大盘对山寨非对称传导与横截面分散度普查", fontsize=13, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.95])
    fig.savefig(FIG_DIR / "fig1_btc_beta_asymmetry_and_dispersion.png", dpi=160)
    plt.close(fig)


def plot_fig2_shock_diffusion() -> None:
    sh = pd.read_csv(HERE / "shock_diffusion_census.csv")
    horizons = [1, 4, 24, 72]
    xh = np.arange(len(horizons))

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 5.8))

    # Left: Shock Dump excess vs BTC (+1H/+4H/+24H/+72H) across liquidity, beta, age, 632 vs 680
    dump = sh[(sh["episode_kind"] == "shock_dump") & (sh["split"] == "FULL")]
    specs = [
        ("ALL_ALTS_632", "全市场山寨 (632币)", "#1f77b4", "-", "o"),
        ("ALL_ALTS_680", "全市场去偏 (680币)", "#1f77b4", "--", "s"),
        ("LIQ_TOP25", "高流动 Top25%", "#2ca02c", "-", "^"),
        ("LIQ_BOT25", "低流动 Bot25%", "#d62728", "-", "v"),
        ("BETA_HIGH", "前置高Beta组", "#9467bd", "-.", "D"),
        ("AGE_NEW_<90d", "次新币 (<90天)", "#ff7f0e", ":", "x"),
    ]
    for grp, lbl, col, ls, mk in specs:
        g = dump[dump["group"] == grp].set_index("horizon_h").reindex(horizons)
        ax1.plot(xh, g["excess_vs_btc_pct"], label=lbl, color=col, linestyle=ls, marker=mk, linewidth=1.8)
    ax1.axhline(0.0, color="black", linewidth=0.9)
    ax1.set_xticks(xh)
    ax1.set_xticklabels(["+1H", "+4H", "+24H", "+72H"])
    ax1.set_ylabel("相对 BTC 超额收益 (%)")
    ax1.set_title("BTC 放量急跌冲击后：山寨相对 BTC 滞后扩散 (1H-72H)")
    ax1.legend(fontsize=8.5, ncol=2)

    # Right: Raw cumulative return BTC vs Alts after Shock Dump vs Mirror Shock Pump
    pump = sh[(sh["episode_kind"] == "shock_pump") & (sh["split"] == "FULL")]
    for df_sub, pfx, col_b, col_a, ls in (
        (dump, "急跌冲击后", "#333333", "#d62728", "-"),
        (pump, "急涨冲击后", "#7f7f7f", "#2ca02c", "--"),
    ):
        gb = df_sub[df_sub["group"] == "BTCUSDT"].set_index("horizon_h").reindex(horizons)
        ga = df_sub[df_sub["group"] == "ALL_ALTS_632"].set_index("horizon_h").reindex(horizons)
        ax2.plot(xh, gb["mean_ret_pct"], label=f"{pfx} BTC 原收益", color=col_b, linestyle=ls, marker="o", linewidth=1.7)
        ax2.plot(xh, ga["mean_ret_pct"], label=f"{pfx} 山寨632 原收益", color=col_a, linestyle=ls, marker="s", linewidth=1.9)
    ax2.axhline(0.0, color="black", linewidth=0.9)
    ax2.set_xticks(xh)
    ax2.set_xticklabels(["+1H", "+4H", "+24H", "+72H"])
    ax2.set_ylabel("冲击后累计平均收益 (%)")
    ax2.set_title("极端放量冲击后原始走势对比（急跌 vs 急涨对称检验）")
    ax2.legend(fontsize=8.5)

    fig.suptitle("Phase 4 第一段：BTC 放量极端冲击后的 1H / 4H / 24H / 72H 跨市场扩散滞后", fontsize=13, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.95])
    fig.savefig(FIG_DIR / "fig2_shock_diffusion_lags.png", dpi=160)
    plt.close(fig)


def plot_fig3_dir_a_and_b_audit() -> None:
    da = pd.read_csv(HERE / "dir_a_summary.csv")
    db = pd.read_csv(HERE / "dir_b_summary.csv")

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.5, 6.2))

    # Left: Direction A Signal vs Random-Alt Control (IS vs Sealed OOS)
    a_items = [
        ("A1_BTC_BEAR_SHORT_WEAK", "IS", "A1 常规池\nIS"),
        ("A1_BTC_BEAR_SHORT_WEAK", "OOS", "A1 常规池\n封印OOS"),
        ("A2_BTC_BEAR_SHORT_WEAK_HIGHLIQ", "IS", "A2 Top100\nIS"),
        ("A2_BTC_BEAR_SHORT_WEAK_HIGHLIQ", "OOS", "A2 Top100\n封印OOS"),
    ]
    x1 = np.arange(len(a_items))
    w1 = 0.25
    sig0, rand0, sig10 = [], [], []
    for arm, sp, _ in a_items:
        r = da[(da["arm_id"] == arm) & (da["split"] == sp)]
        sig0.append(float(r["sig_mean_0slip_pct"].iloc[0]) if len(r) else 0.0)
        rand0.append(float(r["rand_mean_0slip_pct"].iloc[0]) if len(r) else 0.0)
        sig10.append(float(r["sig_mean_10slip_pct"].iloc[0]) if len(r) else 0.0)

    ax1.bar(x1 - w1, sig0, width=w1, label="选弱空单 (0bp滑点)", color="#d62728")
    ax1.bar(x1, rand0, width=w1, label="同期同状态随机空单 (1:5)", color="#7f7f7f")
    ax1.bar(x1 + w1, sig10, width=w1, label="选弱空单 (+10bp滑点)", color="#ff7f0e")
    ax1.axhline(0.0, color="black", linewidth=0.9)
    ax1.set_xticks(x1)
    ax1.set_xticklabels([x[2] for x in a_items])
    ax1.set_ylabel("单期等权篮子净收益 (%)")
    ax1.set_title("方向 A：BTC红云做空弱势山寨 vs 随机山寨对照（选弱增量检验）")
    ax1.legend(fontsize=8.5)

    # Right: Direction B1/B2 across 4 sensitivity variants in Sealed OOS (0bp, 10bp, extreme funding)
    variants = [
        ("base_main632_5m", "主池632\n5m"),
        ("ex_delist30d_top100_5m", "去退市+\nTop100 5m"),
        ("debias_main632_1h_novol", "632无量\n1H对照"),
        ("debias_all680_1h_novol", "680去偏\n1H全池"),
    ]
    x2 = np.arange(len(variants))
    w2 = 0.2
    for idx_off, (arm, col_name, lbl, color) in enumerate([
        ("B1_MN_LONG_TOPK_SHORT_BOTK", "mn_1x_0slip_mean_pct", "B1 多强空弱 (0bp)", "#1f77b4"),
        ("B1_MN_LONG_TOPK_SHORT_BOTK", "mn_1x_10slip_mean_pct", "B1 多强空弱 (+10bp)", "#aec7e8"),
        ("B2_MN_LONG_BTC_SHORT_BOTK", "mn_1x_0slip_mean_pct", "B2 多BTC空弱 (0bp)", "#2ca02c"),
        ("B2_MN_LONG_BTC_SHORT_BOTK", "mn_1x_10slip_mean_pct", "B2 多BTC空弱 (+10bp)", "#98df8a"),
    ]):
        vals = []
        for v, _ in variants:
            r = db[(db["variant"] == v) & (db["arm_id"] == arm) & (db["split"] == "OOS")]
            vals.append(float(r[col_name].iloc[0]) if len(r) else 0.0)
        ax2.bar(x2 + (idx_off - 1.5) * w2, vals, width=w2, label=lbl, color=color)
    ax2.axhline(0.0, color="black", linewidth=0.9)
    ax2.set_xticks(x2)
    ax2.set_xticklabels([v[1] for v in variants])
    ax2.set_ylabel("封印 OOS 单周净收益 (%, 1.0x总名义含4边实费)")
    ax2.set_title("方向 B 封印 OOS：退市剔除 / 高流动 / 680去幸存者偏差敏感性")
    ax2.legend(fontsize=8, ncol=2)

    fig.suptitle("Phase 4 第二段：方向 A 选弱增量 & 方向 B 市场中性对冲（NautilusTrader 1.231.0）", fontsize=13, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.95])
    fig.savefig(FIG_DIR / "fig3_dir_a_and_b_oos_audit.png", dpi=160)
    plt.close(fig)


def plot_fig4_mtm_curves_and_redline() -> None:
    curve_dir = HERE / "curves"
    specs = [
        ("B1_MN_LONG_TOPK_SHORT_BOTK_base_1x", "B1 市场中性 (0.5多强+0.5空弱)", "#1f77b4", "--"),
        ("B2_MN_LONG_BTC_SHORT_BOTK_base_1x", "B2 市场中性 (0.5多BTC+0.5空弱)", "#2ca02c", "--"),
        ("C0_BASE_P1_L3_RISK1.0", "C0 基准: Phase1 L3 (1.0%等风险)", "#7f7f7f", ":"),
        ("C1_REGIME_SWITCH_L3_0.6_PLUS_A1_0.5X", "C1 状态切换: L3(0.6%) + A1空弱(0.5x)", "#d62728", "-"),
        ("C2_DIVERSIFIED_L3_0.5_PLUS_B2_1.0X", "C2 分散组合: L3(0.5%) + B2中性(1.0x)", "#9467bd", "-"),
        ("C3_DIVERSIFIED_L3_0.5_PLUS_B1_1.0X", "C3 分散组合: L3(0.5%) + B1中性(1.0x)", "#ff7f0e", "-."),
        ("C4_P1_L3S1_0.6_WITH_IS_P3_S1_FILTER", "C4 降险L3S1(0.6%) + Phase3 IS过滤", "#8c564b", "-."),
    ]
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(14.5, 9.2), sharex=True, gridspec_kw={"height_ratios": [2.1, 1.2]})
    for fname, lbl, col, ls in specs:
        p = curve_dir / f"{fname}.parquet"
        if not p.exists():
            continue
        df = pd.read_parquet(p)
        dt = pd.to_datetime(df["ts_ms"], unit="ms", utc=True)
        ax1.plot(dt, df["mtm_close_eq"], label=lbl, color=col, linestyle=ls, linewidth=1.6)
        ax2.plot(dt, -df["dd_comove_pct"], label=lbl, color=col, linestyle=ls, linewidth=1.35)

    ax1.axvline(OOS_START_DT, color="#222222", linestyle=":", linewidth=1.8, label="封印 OOS 起点 (2025-07-01)")
    ax2.axvline(OOS_START_DT, color="#222222", linestyle=":", linewidth=1.8)
    ax2.axhline(-35.0, color="#c0392b", linestyle="--", linewidth=1.6, label="35% MTM 最大回撤红线")

    ax1.set_yscale("log")
    ax1.set_ylabel("逐小时 MTM 净值 (USDT, 对数坐标)")
    ax1.set_title("方向 B & 方向 C 跨 Phase 组合：6年逐小时 MTM 净值与同步盘中最差回撤审计 (OKX Lv1实费, 0bp滑点)")
    ax1.legend(loc="upper left", fontsize=8.3, ncol=2)

    ax2.set_ylabel("逐小时同步盘中最差 MTM 回撤 (%)")
    ax2.set_xlabel("UTC 时间（IS: 2020-03 ~ 2025-06 | 封印 OOS: 2025-07 ~ 2026-10-27）")
    ax2.legend(loc="lower left", fontsize=8.0, ncol=2)

    fig.tight_layout()
    fig.savefig(FIG_DIR / "fig4_dir_c_mtm_curves_and_redline.png", dpi=160)
    plt.close(fig)


def main() -> int:
    plot_fig1_beta_asymmetry_and_dispersion()
    plot_fig2_shock_diffusion()
    plot_fig3_dir_a_and_b_audit()
    plot_fig4_mtm_curves_and_redline()
    print(f"Saved 4 Chinese figures to {FIG_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
