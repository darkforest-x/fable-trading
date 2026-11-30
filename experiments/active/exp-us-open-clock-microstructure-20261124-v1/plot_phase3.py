"""Generate 4 publication-quality Chinese figures for Phase 3 US-Open Clock Microstructure Study.

Run with:
  /Users/zhangzc/.local/bin/vectorbt-python experiments/active/exp-us-open-clock-microstructure-20261124-v1/plot_phase3.py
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

plt.rcParams.update({
    "font.sans-serif": ["Hiragino Sans GB", "Heiti SC", "Arial Unicode MS", "DejaVu Sans"],
    "axes.unicode_minus": False,
    "figure.facecolor": "white",
    "axes.facecolor": "#fafafa",
    "axes.grid": True,
    "grid.alpha": 0.35,
    "font.size": 10,
})


def plot_fig1_intraday_5m_curves() -> None:
    """Fig 1: 08:00-13:00 ET 5m-by-5m volatility, volume multiple & mean return (Clean vs Macro vs Closed; Pre-ETF vs Post-ETF)."""
    df = pd.read_csv(HERE / "curve_5m_0800_1300.csv")
    fig, axes = plt.subplots(3, 2, figsize=(15, 11.5), sharex=True)

    tick_idx = [0, 6, 12, 18, 24, 30, 36, 42, 48, 54, 59]
    tick_lbl = ["08:00", "08:30", "09:00", "09:30", "10:00", "10:30", "11:00", "11:30", "12:00", "12:30", "12:55"]

    # Left col: BTCUSDT FULL across day regimes
    reg_specs = [
        ("clean_nyse", "纯净美股交易日 (去宏观/FOMC)", "#1f77b4", "-", 1.8),
        ("macro_0830", "08:30 宏观日 (CPI/NFP/PPI)", "#d62728", "-", 1.6),
        ("nyse_half_day", "NYSE 13:00 早闭半日市", "#9467bd", "-.", 1.3),
        ("closed_all", "周末/NYSE休市安慰剂", "#7f7f7f", "--", 1.5),
    ]
    sub_btc = df[(df["group"] == "BTCUSDT") & (df["era"] == "FULL")]
    for rname, lbl, col, ls, lw in reg_specs:
        g = sub_btc[sub_btc["day_regime"] == rname].sort_values("slot_idx")
        if g.empty:
            continue
        x = g["slot_idx"].to_numpy()
        axes[0, 0].plot(x, g["mean_abs_ret_bp"], label=lbl, color=col, linestyle=ls, linewidth=lw)
        axes[1, 0].plot(x, g["mean_vol_mult"], label=lbl, color=col, linestyle=ls, linewidth=lw)
        axes[2, 0].plot(x, g["mean_ret_bp"], label=lbl, color=col, linestyle=ls, linewidth=lw)

    # Right col: Clean NYSE days comparing Pre-ETF vs Post-ETF across BTC & ALL_632_EW
    era_specs = [
        ("BTCUSDT", "pre_etf", "BTC 前ETF期 (2020-03~2024-01)", "#1f77b4", "--", 1.6),
        ("BTCUSDT", "post_etf", "BTC ETF上市后 (2024-01~2026-10)", "#1f77b4", "-", 2.0),
        ("ALL_632_EW", "pre_etf", "全市场632币等权 前ETF期", "#ff7f0e", "--", 1.5),
        ("ALL_632_EW", "post_etf", "全市场632币等权 ETF上市后", "#ff7f0e", "-", 1.9),
    ]
    for grp, era, lbl, col, ls, lw in era_specs:
        g = df[(df["group"] == grp) & (df["era"] == era) & (df["day_regime"] == "clean_nyse")].sort_values("slot_idx")
        if g.empty:
            continue
        x = g["slot_idx"].to_numpy()
        axes[0, 1].plot(x, g["mean_abs_ret_bp"], label=lbl, color=col, linestyle=ls, linewidth=lw)
        axes[1, 1].plot(x, g["mean_vol_mult"], label=lbl, color=col, linestyle=ls, linewidth=lw)
        axes[2, 1].plot(x, g["mean_ret_bp"], label=lbl, color=col, linestyle=ls, linewidth=lw)

    for ax in axes.flat:
        ax.axvline(6, color="#d62728", linestyle=":", alpha=0.6, linewidth=1.1)   # 08:30 ET
        ax.axvline(18, color="#2ca02c", linestyle=":", alpha=0.8, linewidth=1.4)  # 09:30 ET
        ax.axvline(24, color="#555555", linestyle=":", alpha=0.5, linewidth=1.0)  # 10:00 ET

    axes[2, 0].axhline(0.0, color="black", linewidth=0.8)
    axes[2, 1].axhline(0.0, color="black", linewidth=0.8)

    axes[0, 0].set_title("BTCUSDT：08:00-13:00 ET 混杂剥离（纯净日 vs 宏观日 vs 休市安慰剂）")
    axes[0, 1].set_title("纯净美股交易日：前ETF期 vs ETF上市后（BTC vs 全市场632币等权）")
    axes[0, 0].set_ylabel("5m 绝对收益均值 (bp)")
    axes[1, 0].set_ylabel("5m 成交量倍数 (vs 7日因果基线)")
    axes[2, 0].set_ylabel("5m 收益均值 (bp)")
    axes[2, 0].set_xlabel("纽约时间 ET（红虚线=08:30宏观 / 绿虚线=09:30开盘 / 灰虚线=10:00）")
    axes[2, 1].set_xlabel("纽约时间 ET（红虚线=08:30宏观 / 绿虚线=09:30开盘 / 灰虚线=10:00）")

    axes[0, 0].legend(loc="upper right", fontsize=8.5)
    axes[0, 1].legend(loc="upper right", fontsize=8.5)
    for c_i in (0, 1):
        axes[2, c_i].set_xticks(tick_idx)
        axes[2, c_i].set_xticklabels(tick_lbl, rotation=20)

    fig.suptitle("Phase 3 维度一：6年美股开盘时钟微结构曲线（精确 EDT/EST 纽约时间）", fontsize=13, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.97])
    fig.savefig(FIG_DIR / "fig1_intraday_5m_microstructure_et.png", dpi=160)
    plt.close(fig)


def plot_fig2_stophunt_rates() -> None:
    """Fig 2: Stop-Hunt sweep & 10:00-11:30 reclaim rates across groups, day regimes, and ETF eras."""
    df = pd.read_csv(HERE / "stophunt_rates_summary.csv")
    groups = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "ALL_632_EW", "TIER_TOP30", "TIER_MID", "TIER_TAIL"]
    g_labels = ["BTC", "ETH", "SOL", "全市场632", "Top30流动", "中盘31-150", "尾币>150"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 6))
    x = np.arange(len(groups))
    w = 0.25

    # Left: Sweep rate (Up + Down average) Clean NYSE Pre-ETF vs Post-ETF vs Closed Placebo
    def _vals(era: str, reg: str, col: str) -> list[float]:
        out = []
        for g in groups:
            r = df[(df["group"] == g) & (df["era"] == era) & (df["day_regime"] == reg)]
            out.append(float(r[col].iloc[0]) if len(r) else 0.0)
        return out

    sw_pre = [0.5 * (a + b) for a, b in zip(_vals("pre_etf", "clean_nyse", "sweep_up_pct"), _vals("pre_etf", "clean_nyse", "sweep_dn_pct"))]
    sw_post = [0.5 * (a + b) for a, b in zip(_vals("post_etf", "clean_nyse", "sweep_up_pct"), _vals("post_etf", "clean_nyse", "sweep_dn_pct"))]
    sw_closed = [0.5 * (a + b) for a, b in zip(_vals("FULL", "closed_all", "sweep_up_pct"), _vals("FULL", "closed_all", "sweep_dn_pct"))]

    ax1.bar(x - w, sw_pre, width=w, label="纯净交易日 · 前ETF期", color="#5da5da")
    ax1.bar(x, sw_post, width=w, label="纯净交易日 · ETF上市后", color="#1f77b4")
    ax1.bar(x + w, sw_closed, width=w, label="周末/休市安慰剂 (全期)", color="#999999")
    ax1.set_xticks(x)
    ax1.set_xticklabels(g_labels, rotation=15)
    ax1.set_ylabel("09:30-10:00 ET 单侧突破亚欧盘极值概率 (%)")
    ax1.set_title("09:30-10:00 ET 扫破亚欧盘 (00:00-09:25) 高/低点频率")
    ax1.legend(fontsize=9)

    # Right: Reclaim rate by 11:30 ET close (mean of up-reclaim & down-reclaim)
    rc_pre = [0.5 * (a + b) for a, b in zip(_vals("pre_etf", "clean_nyse", "reclaim_up_1130_pct"), _vals("pre_etf", "clean_nyse", "reclaim_dn_1130_pct"))]
    rc_post = [0.5 * (a + b) for a, b in zip(_vals("post_etf", "clean_nyse", "reclaim_up_1130_pct"), _vals("post_etf", "clean_nyse", "reclaim_dn_1130_pct"))]
    rc_closed = [0.5 * (a + b) for a, b in zip(_vals("FULL", "closed_all", "reclaim_up_1130_pct"), _vals("FULL", "closed_all", "reclaim_dn_1130_pct"))]

    ax2.bar(x - w, rc_pre, width=w, label="纯净交易日 · 前ETF期", color="#f15854", alpha=0.65)
    ax2.bar(x, rc_post, width=w, label="纯净交易日 · ETF上市后", color="#d62728")
    ax2.bar(x + w, rc_closed, width=w, label="周末/休市安慰剂 (全期)", color="#999999")
    ax2.axhline(50.0, color="black", linestyle="--", linewidth=0.9, alpha=0.6)
    ax2.set_xticks(x)
    ax2.set_xticklabels(g_labels, rotation=15)
    ax2.set_ylabel("11:30 ET 收盘收回亚欧盘区间内概率 (%)")
    ax2.set_ylim(0, 74)
    ax2.set_title("扫破后 11:30 ET 收盘假突破收回率（Stop-Hunt 检验）")
    ax2.legend(loc="upper right", fontsize=9)

    fig.suptitle("Phase 3 维度二：美股开盘前30分钟 Stop-Hunt 扫损率与假突破收回演变", fontsize=13, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.95])
    fig.savefig(FIG_DIR / "fig2_stophunt_rates_and_eras.png", dpi=160)
    plt.close(fig)


def plot_fig3_ae_vs_us_buckets() -> None:
    """Fig 3: Asia-Europe (00:00-09:25 ET) quintile buckets vs US 09:30-11:30 & 09:30-16:00 returns."""
    bk = pd.read_csv(HERE / "ae_vs_us_buckets.csv")
    corr = pd.read_csv(HERE / "ae_vs_us_correlation.csv")
    blabels = ["Q1_BigDrop", "Q2_Drop", "Q3_Flat", "Q4_Rise", "Q5_BigRise"]
    bnames = ["Q1\n亚欧大跌", "Q2\n亚欧小跌", "Q3\n亚欧横盘", "Q4\n亚欧小涨", "Q5\n亚欧大涨"]

    fig, axes = plt.subplots(2, 2, figsize=(14.5, 9.5))
    x = np.arange(len(blabels))
    w = 0.35

    panels = [
        (axes[0, 0], "BTCUSDT", "us2h_mean_bp", "BTCUSDT：亚欧盘分桶 → 美股前2h (09:30-11:30 ET) 收益"),
        (axes[0, 1], "ALL_632_EW", "us2h_mean_bp", "全市场632币等权：亚欧盘分桶 → 美股前2h (09:30-11:30 ET)"),
        (axes[1, 0], "BTCUSDT", "usfull_mean_bp", "BTCUSDT：亚欧盘分桶 → 美股全日 (09:30-16:00 ET) 收益"),
        (axes[1, 1], "ALL_632_EW", "usfull_mean_bp", "全市场632币等权：亚欧盘分桶 → 美股全日 (09:30-16:00 ET)"),
    ]
    for ax, grp, col, title in panels:
        pre = bk[(bk["group"] == grp) & (bk["era"] == "pre_etf") & (bk["day_regime"] == "nyse_open_all")].set_index("ae_bucket").reindex(blabels)
        post = bk[(bk["group"] == grp) & (bk["era"] == "post_etf") & (bk["day_regime"] == "nyse_open_all")].set_index("ae_bucket").reindex(blabels)
        ax.bar(x - w / 2, pre[col].fillna(0.0), width=w, label="前ETF期 (2020-03~2024-01)", color="#5da5da")
        ax.bar(x + w / 2, post[col].fillna(0.0), width=w, label="ETF上市后 (2024-01~2026-10)", color="#e67e22")
        ax.axhline(0.0, color="black", linewidth=0.9)

        # Annotate OLS beta & p from correlation table
        c_pre = corr[(corr["group"] == grp) & (corr["era"] == "pre_etf") & (corr["day_regime"] == "nyse_open_all")]
        c_post = corr[(corr["group"] == grp) & (corr["era"] == "post_etf") & (corr["day_regime"] == "nyse_open_all")]
        bcol = "us2h_ols_beta" if "2h" in col else "usfull_ols_beta"
        pcol = "us2h_beta_p_two" if "2h" in col else "usfull_beta_p_two"
        note = ""
        if len(c_pre):
            note += f"前ETF β={c_pre[bcol].iloc[0]:+.3f} (p={c_pre[pcol].iloc[0]:.3f})\n"
        if len(c_post):
            note += f"后ETF β={c_post[bcol].iloc[0]:+.3f} (p={c_post[pcol].iloc[0]:.3f})"
        ax.text(0.03, 0.96, note.strip(), transform=ax.transAxes, va="top", fontsize=8.5,
                bbox={"boxstyle": "round,pad=0.3", "facecolor": "white", "alpha": 0.92, "edgecolor": "#cccccc"})
        ymin, ymax = ax.get_ylim()
        ax.set_ylim(ymin, ymax * 1.28 if ymax > 0 else ymax + 10.0)
        ax.set_xticks(x)
        ax.set_xticklabels(bnames)
        ax.set_ylabel("美股时段均收益 (bp)")
        ax.set_title(title)
        ax.legend(loc="upper right", fontsize=8.5)

    fig.suptitle("Phase 3 维度三：亚欧盘 (00:00-09:25 ET) 与美股时段收益延续/反转分桶检验", fontsize=13, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.96])
    fig.savefig(FIG_DIR / "fig3_asia_eu_vs_us_buckets.png", dpi=160)
    plt.close(fig)


def plot_fig4_p1_sessions_and_oos() -> None:
    """Fig 4: Phase 1 L3/S1 by NY session + Phase 3 NautilusTrader IS vs Sealed OOS strategy audit."""
    p1s = pd.read_csv(HERE / "phase1_ny_session_crosscheck.csv")
    st = pd.read_csv(HERE / "phase3_strategy_summary.csv")

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.5, 6.2))

    # Left: Phase 1 L3 & S1 mean net R across NY sessions (IS vs OOS)
    sessions = [
        "asia_1900_0200", "europe_0200_0800", "pre_us_0800_0930",
        "us_open_0930_1130", "us_mid_1130_1600", "us_after_1600_1900",
    ]
    s_labels = ["亚盘\n19:00-02:00", "欧盘\n02:00-08:00", "美前/宏观\n08:00-09:30", "美股开盘\n09:30-11:30", "美股中尾盘\n11:30-16:00", "美股盘后\n16:00-19:00"]
    xs = np.arange(len(sessions))
    w = 0.2
    specs = [
        ("L3_1h_break_btc_bull_long", "IS", "L3 IS", "#2ca02c", 0.55),
        ("L3_1h_break_btc_bull_long", "OOS", "L3 OOS", "#2ca02c", 1.0),
        ("S1_4h_break_reclaim_short", "IS", "S1 IS", "#d62728", 0.55),
        ("S1_4h_break_reclaim_short", "OOS", "S1 OOS", "#d62728", 1.0),
    ]
    offsets = [-1.5 * w, -0.5 * w, 0.5 * w, 1.5 * w]
    for (scen, sp, lbl, col, alp), off in zip(specs, offsets):
        g = p1s[(p1s["scenario"] == scen) & (p1s["split"] == sp) & (p1s["axis"] == "ny_session")].set_index("bucket").reindex(sessions)
        ax1.bar(xs + off, g["mean_net_r"].fillna(0.0), width=w, label=lbl, color=col, alpha=alp)
    ax1.axhline(0.0, color="black", linewidth=0.9)
    ax1.set_xticks(xs)
    ax1.set_xticklabels(s_labels, fontsize=8.5)
    ax1.set_ylabel("单笔净期望 (R, OKX Lv1实费)")
    ax1.set_title("Phase 1 L3/S1 按精确纽约时段表现分化 (IS vs 封印OOS)")
    ax1.legend(ncol=2, fontsize=8.5)

    # Right: Phase 3 locked strategies NautilusTrader IS vs Sealed OOS (0bp & 10bp slip)
    sub_st = st[(st["path_mode"].isin(["OHLC", "NA_NO_TP"])) & (st["split"].isin(["IS", "OOS"]))]
    sids = sorted(sub_st["strategy_id"].unique().tolist())
    short_names = [s.replace("P3_", "").replace("_TP2R", "").replace("_MAJORS", "\n(主流)").replace("_TOP30", "\n(Top30)") for s in sids]
    x2 = np.arange(len(sids))
    w2 = 0.26

    def _get(split_v: str, slip_v: float) -> list[float]:
        out = []
        for s in sids:
            r = sub_st[(sub_st["strategy_id"] == s) & (sub_st["split"] == split_v) & (sub_st["slip_bp"] == slip_v)]
            out.append(float(r["mean_net_r"].iloc[0]) if len(r) else 0.0)
        return out

    ax2.bar(x2 - w2, _get("IS", 0.0), width=w2, label="IS 净期望 (0bp滑点)", color="#1f77b4")
    ax2.bar(x2, _get("OOS", 0.0), width=w2, label="封印OOS 净期望 (0bp滑点)", color="#d62728")
    ax2.bar(x2 + w2, _get("OOS", 10.0), width=w2, label="封印OOS 净期望 (+10bp滑点)", color="#ff7f0e")
    ax2.axhline(0.0, color="black", linewidth=0.9)
    ax2.set_xticks(x2)
    ax2.set_xticklabels(short_names, fontsize=8, rotation=12)
    ax2.set_ylabel("单笔净期望 (R, NautilusTrader 1.231.0)")
    ax2.set_title("Phase 3 锁定微结构候选：NautilusTrader IS vs 封印OOS 盲测")
    ax2.legend(fontsize=8.5)

    fig.suptitle("Phase 3 维度四 & 交易盲测：纽约时段交叉分化与 NautilusTrader 封印OOS结果", fontsize=13, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.95])
    fig.savefig(FIG_DIR / "fig4_p1_ny_session_and_oos_nautilus.png", dpi=160)
    plt.close(fig)


def main() -> int:
    plot_fig1_intraday_5m_curves()
    plot_fig2_stophunt_rates()
    plot_fig3_ae_vs_us_buckets()
    plot_fig4_p1_sessions_and_oos()
    print(f"Saved 4 Chinese figures to {FIG_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
