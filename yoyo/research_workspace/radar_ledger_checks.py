"""Verify frozen Playbook studies without replaying or changing any fills.

Run once per study after its builder. The R2 diagnostic omits a whole group
when any potential 240h holding window straddles a calendar boundary. This
uses the allowed horizon rather than selecting on realized holding length.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.research_workspace import radar_cloud_panic as hourly
from yoyo.research_workspace import radar_cloud_panic_stats as stats
from yoyo.research_workspace import radar_r2_support as r2
from yoyo.research_workspace import radar_reclaim as base

H = hourly.H


def within(ts):
    """True if the whole allowed horizon fits before its period cutoff."""
    return ts + 240 * H <= np.where(ts < r2.CUT, r2.CUT, r2.END)


def checked_r2(frame):
    """Reconcile the received order prices, risk, sides and execution fees."""
    gross = (frame.exit_price - frame.entry) / frame.risk
    fee = (
        frame.entry * 0.0005
        + np.where(frame.reason == 4, 0.0002, 0.0005) * frame.exit_price
    ) / frame.risk
    if not (
        frame.side.eq(1).all()
        and frame.entry_ms.eq(frame.confirm_close_ms).all()
        and frame.exit_ms.ge(frame.entry_ms).all()
        and frame.exit_ms.le(r2.END).all()
        and np.allclose(gross, frame.gross_r, rtol=0, atol=1e-7)
        and np.allclose(fee, frame.fee_r, rtol=0, atol=1e-7)
        and np.allclose(gross - fee, frame.net_r, rtol=0, atol=1e-7)
    ):
        raise ValueError("R2 ledger drift")
    return {
        "rows": len(frame),
        "crossing_exits": int(
            ((frame.entry_ms < r2.CUT) & (frame.exit_ms > r2.CUT)).sum()
        ),
        "gap_censored": int(frame.gap_censored.sum()),
        "fee_max_error": (fee - frame.fee_r).abs().max(),
    }


def audit_r2():
    root = r2.EXP
    sig = pd.read_parquet(root / "signals.parquet")
    ctrl = pd.read_parquet(root / "controls.parquet")
    result = {"signals": checked_r2(sig), "controls": checked_r2(ctrl)}
    linked = ctrl.merge(
        sig, on="group_id", suffixes=("_c", "_s"), validate="m:1", how="left"
    )
    a, b = linked.entry_ms_c, linked.entry_ms_s
    if not (
        linked.symbol_c.eq(linked.symbol_s).all()
        and linked.control_vol_bin.eq(linked.vol_bin).all()
        and ((a // (6 * H)) % 4 == (b // (6 * H)) % 4).all()
        and ((a < r2.CUT) == (b < r2.CUT)).all()
        and (a - b).abs().between(12 * H, 720 * H).all()
    ):
        raise ValueError("R2 control time or volatility mismatch")
    good = (
        within(a)
        & within(b)
        & ~linked.gap_censored_c.astype(bool)
        & ~linked.gap_censored_s.astype(bool)
    )
    ids = linked.loc[good].group_id.unique()
    omit = linked.loc[~good].group_id.unique()
    p = pd.read_parquet(root / "paired.parquet")
    p = p[(p.slip_bp == 0) & ~p.funding & p.group_id.isin(ids) & ~p.group_id.isin(omit)]
    if p.duplicated("group_id").any():
        raise ValueError("Repeated R2 pair")
    out = {}
    for name in ["IS", "OOS", "FULL"]:
        q = p if name == "FULL" else p[p.split == name]
        g = q.merge(
            sig[["group_id", "gross_r", "exit_ms", "reason"]],
            on="group_id",
            validate="1:1",
        )
        g["week"] = (g.confirm_close_ms + 72 * H) // (168 * H)
        d = {}
        for flag, label in [(True, "support"), (False, "absent")]:
            h = g[g.has_support == flag]
            d[label] = {
                "n": len(h),
                "weeks": h.week.nunique(),
                "gross_r": h.gross_r.mean(),
                "net_r": h.signal_r.mean(),
                "control_r": h.control_r.mean(),
                "win_rate": (h.signal_r > 0).mean(),
                "worst_r": h.signal_r.min(),
                "expiry_sum": h.loc[h.reason == 0, "signal_r"].sum(),
            }
        for col in ["signal_r", "excess_r"]:
            x = g.assign(value=g[col])
            d[col] = base.interval(
                x[x.has_support],
                x[~x.has_support],
                r2.CFG["seed"],
                r2.CFG["bootstrap_draws"],
            )
        out[name] = d
    result.update(
        complete_window=out,
        match_origin=ctrl.match_origin.value_counts().to_dict(),
        command=".venv/bin/python -m yoyo.research_workspace.radar_ledger_checks m2",
        excluded_matched_groups=len(omit),
        note="Supplementary complete-horizon sensitivity only, excluding any group with a gap-censored outcome. Primary data preserved.",
    )
    return root, result


def verify_timed(f):
    """Reconcile the two native closes exactly and both taker fees on actual notional."""
    ratio = f.exit_price / f.entry_price
    err = (f.fee_bp - 5 * (1 + ratio)).abs()
    if not (
        (f.entry_ms - f.decision_ms).eq(H).all()
        and (f.exit_ms - f.entry_ms).eq(24 * H).all()
        and err.le(1e-5).all()
        and np.allclose(f.net_bp, 1e4 * (ratio - 1) - f.fee_bp, atol=1e-6, rtol=0)
    ):
        raise ValueError("Timed fill mismatch")
    return float(err.max())


def audit_hourly(study):
    root = hourly.OUTS[study]
    e, paths, f = stats.event_table(root)
    info = {
        "fee_max_error_bp": verify_timed(f),
        "unique_fills": len(f),
        "paired": int(e.control_net.notna().sum()),
    }
    trials = paths[paths.draw > 0].merge(
        e, on="event_id", suffixes=("_c", "_s"), validate="m:1"
    )
    a, b = trials.decision_ms_c, trials.decision_ms_s
    if not (
        trials.symbol_c.eq(trials.symbol_s).all()
        and (a - b).abs().between(26 * H, 720 * H).all()
        and ((a // (6 * H)) % 4 == (b // (6 * H)) % 4).all()
        and ((a < hourly.SPLIT) == (b < hourly.SPLIT)).all()
        and (
            f.exit_ms < np.where(f.decision_ms < hourly.SPLIT, hourly.SPLIT, hourly.END)
        ).all()
    ):
        raise ValueError("Timed control mismatch")
    groups = []
    for (period, label), g in e[e.control_net.notna()].groupby(["segment", "group"]):
        groups.append(
            {
                "period": period,
                "group": label,
                "count": len(g),
                "symbols": g.symbol.nunique(),
                "net_bp": g.net_bp.mean(),
                "random_bp": g.control_net.mean(),
                "worst_bp": g.net_bp.min(),
                "worst_random_bp": g.control_net.min(),
                "p05_bp": g.net_bp.quantile(0.05),
                "p05_random_bp": g.control_net.quantile(0.05),
                "independent_trends_or_episodes": len(
                    g.drop_duplicates(
                        ["symbol", "trend_start_ms"]
                        if study == "m3"
                        else ["decision_ms"]
                    )
                ),
            }
        )
    info.update(
        per_fill_diagnostics=groups,
        note="Risk is per paired fill. M4 primary estimates remain equally weighted by episode, not by fill. No capital simulation.",
        command=f".venv/bin/python -m yoyo.research_workspace.radar_ledger_checks {study}",
    )
    return root, info


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("study", choices=["m2", "m3", "m4"])
    key = parser.parse_args().study
    root, result = audit_r2() if key == "m2" else audit_hourly(key)
    files = [
        p for p in sorted(root.iterdir()) if p.is_file() and p.name != "checks.json"
    ]
    record = base.receipt(
        root,
        files,
        {
            "audit_sha256": base.digest(Path(__file__)),
            "results": result,
            "training_eligible": False,
            "production_eligible": False,
        },
    )
    record["builder_sha256"] = record["audit_sha256"]
    base.write(root / "checks.json", record)
