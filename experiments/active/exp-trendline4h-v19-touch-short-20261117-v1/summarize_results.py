"""Summarize NautilusTrader results for exp-trendline4h-v19-touch-short-20261117-v1."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent


def stats_block(df: pd.DataFrame) -> dict:
    if df.empty:
        return {"n": 0}
    net = df["net_r"].to_numpy(float)
    gross = df["gross_r"].to_numpy(float)
    fee = df["fee_r"].to_numpy(float)
    bp = df["net_notional_bp"].to_numpy(float)
    pos = net[net > 0].sum()
    neg = -net[net < 0].sum()
    pf = float(pos / neg) if neg > 0 else float("inf")
    return {
        "n": int(len(df)),
        "win_rate_pct": round(float((net > 0).mean() * 100.0), 2),
        "tp_rate_pct": round(float((df["reason"] == 4).mean() * 100.0), 2),
        "sl_rate_pct": round(float((df["reason"] == 1).mean() * 100.0), 2),
        "censored": int(df["censored"].sum()),
        "ambiguous": int(df["ambiguous"].sum()),
        "mean_gross_r": round(float(gross.mean()), 4),
        "mean_fee_r": round(float(fee.mean()), 4),
        "mean_net_r": round(float(net.mean()), 4),
        "median_net_r": round(float(np.median(net)), 4),
        "sum_net_r": round(float(net.sum()), 2),
        "pf_r": round(pf, 3),
        "mean_net_bp": round(float(bp.mean()), 2),
        "median_net_bp": round(float(np.median(bp)), 2),
        "mean_risk_pct": round(float((df["risk"] / df["entry"] * 100.0).mean()), 3),
        "median_risk_pct": round(float(np.median(df["risk"] / df["entry"] * 100.0)), 3),
        "median_hold_h": round(float(df["hold_h"].median()), 1),
    }


def paired_day_bootstrap(sig: pd.DataFrame, ctrl: pd.DataFrame, rng: np.random.Generator, draws: int = 2000) -> dict:
    if sig.empty or ctrl.empty:
        return {}
    ctrl_grp = ctrl.groupby("group", as_index=False)[["net_r", "net_notional_bp"]].mean().rename(
        columns={"net_r": "ctrl_net_r", "net_notional_bp": "ctrl_net_bp"}
    )
    merged = sig.merge(ctrl_grp, on="group", how="inner")
    if merged.empty:
        return {}
    merged["diff_r"] = merged["net_r"] - merged["ctrl_net_r"]
    merged["diff_bp"] = merged["net_notional_bp"] - merged["ctrl_net_bp"]
    merged["day"] = pd.to_datetime(merged["close_ms"], unit="ms", utc=True).dt.strftime("%Y-%m-%d")

    day_sums = merged.groupby("day", as_index=False).agg(
        n=("diff_r", "count"),
        sum_r=("diff_r", "sum"),
        sum_bp=("diff_bp", "sum"),
    )
    n_days = len(day_sums)
    ns = day_sums["n"].to_numpy(float)
    sr = day_sums["sum_r"].to_numpy(float)
    sb = day_sums["sum_bp"].to_numpy(float)

    boot_r = np.empty(draws)
    boot_bp = np.empty(draws)
    for d in range(draws):
        idx = rng.integers(0, n_days, size=n_days)
        tot_n = ns[idx].sum()
        boot_r[d] = sr[idx].sum() / tot_n
        boot_bp[d] = sb[idx].sum() / tot_n

    # Two-sided day-block sign-flip permutation p-value
    obs_r = float(merged["diff_r"].mean())
    perm_r = np.empty(draws)
    for d in range(draws):
        signs = rng.choice([-1.0, 1.0], size=n_days)
        perm_r[d] = (sr * signs).sum() / ns.sum()
    p_val = float((np.abs(perm_r) >= abs(obs_r)).mean())

    return {
        "paired_n": int(len(merged)),
        "days": int(n_days),
        "diff_net_r": round(obs_r, 4),
        "diff_net_r_ci95": [round(float(np.percentile(boot_r, 2.5)), 4), round(float(np.percentile(boot_r, 97.5)), 4)],
        "diff_net_bp": round(float(merged["diff_bp"].mean()), 2),
        "diff_net_bp_ci95": [round(float(np.percentile(boot_bp, 2.5)), 2), round(float(np.percentile(boot_bp, 97.5)), 2)],
        "day_sign_flip_p": round(p_val, 4),
    }


def main() -> int:
    res = pd.read_csv(HERE / "results.csv")
    touches = pd.read_csv(HERE / "raw_touch_events.csv")
    lines = pd.read_csv(HERE / "v19_lines.csv")
    build_stats = json.loads((HERE / "build_stats.json").read_text())

    # Attach line lifecycle phase (active vs tail) using v19_lines + raw_touch_events
    touch_meta = touches[["symbol", "candle_ms", "a_ms", "b_ms", "confirmed_ms"]].merge(
        lines[["symbol", "a_ms", "b_ms", "retired_ms", "touch_until_ms"]],
        on=["symbol", "a_ms", "b_ms"],
        how="left",
    )
    touch_meta["phase"] = np.where(
        touch_meta["retired_ms"].notna() & (touch_meta["confirmed_ms"] > touch_meta["retired_ms"]),
        "tail",
        "active",
    )
    touch_meta = touch_meta.drop_duplicates(subset=["symbol", "candle_ms", "a_ms", "b_ms"])
    res = res.merge(touch_meta[["symbol", "candle_ms", "a_ms", "b_ms", "phase"]],
                    on=["symbol", "candle_ms", "a_ms", "b_ms"], how="left")
    res["year"] = pd.to_datetime(res["close_ms"], unit="ms", utc=True).dt.year
    res["tier"] = np.where(
        res["symbol"].isin(["BTC-USDT-SWAP", "ETH-USDT-SWAP", "SOL-USDT-SWAP"]),
        "majors",
        "alts",
    )

    rng = np.random.default_rng(20261117)
    out: dict = {
        "build_stats": build_stats,
        "arms": {},
    }

    for arm, ag in res.groupby("arm", sort=True):
        sig = ag[ag["kind"] == "signal"].copy()
        ctrl = ag[ag["kind"] == "control"].copy()
        arm_summary = {
            "signal": stats_block(sig),
            "control": stats_block(ctrl),
            "paired_vs_control": paired_day_bootstrap(sig, ctrl, rng),
            "by_year": {},
            "by_tier": {},
            "by_phase": {},
            "excl_top10_trades_sum_net_r": round(float(sig["net_r"].sort_values().iloc[:-10].sum()), 2) if len(sig) > 10 else 0.0,
            "ambiguous_sensitivity": {},
        }
        for yr, yg in sig.groupby("year"):
            yc = ctrl[ctrl["year"] == yr]
            arm_summary["by_year"][str(int(yr))] = {
                "signal": stats_block(yg),
                "control": stats_block(yc),
            }
        for tier, tg in sig.groupby("tier"):
            tc = ctrl[ctrl["tier"] == tier]
            arm_summary["by_tier"][str(tier)] = {
                "signal": stats_block(tg),
                "control": stats_block(tc),
            }
        for ph, pg in sig.groupby("phase"):
            arm_summary["by_phase"][str(ph)] = stats_block(pg)

        amb = sig[sig["ambiguous"] == 1]
        if not amb.empty:
            r_mult = float(sig["r_multiple"].iloc[0])
            # Upper bound if every ambiguous OHLC dual-touch bar had hit TP (maker) instead of SL (taker)
            delta_per_trade = (r_mult - (-1.0))
            arm_summary["ambiguous_sensitivity"] = {
                "ambiguous_signal_count": int(len(amb)),
                "ambiguous_stopped_out_count": int((amb["reason"] == 1).sum()),
                "if_all_ambiguous_won_mean_net_r_upper_est": round(
                    float(sig["net_r"].mean() + ((amb["reason"] == 1).sum() * delta_per_trade) / len(sig)), 4
                ),
            }
        else:
            arm_summary["ambiguous_sensitivity"] = {"ambiguous_signal_count": 0}

        out["arms"][str(arm)] = arm_summary

    (HERE / "summary.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
