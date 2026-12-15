"""Compare two existing exits on frozen R2 support entries and their controls.

The Dec 15 R2 ledger fixes the population and matching. Reuse identical Dec 2
Nautilus fills when available, and run only missing cloud exits with the
original adapter. Eligibility depends on the entire allowed horizon, not on
the observed exit. No portfolio, parameter search or training is performed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.research_workspace import radar_r2_support as r2

ROOT = Path(__file__).resolve().parents[2]
EXP = ROOT / "experiments/active/exp-m2-rebreak-exit-um632-20261215-v1"
CFG = json.loads((EXP / "config.json").read_text())
PRIOR = ROOT / CFG["signal_source"]
LEDGER = ROOT / CFG["ledger_source"]
SHARED = ROOT / CFG["shared"]
H = 3_600_000
M5 = H // 12
HOLD = 240 * H
CUT = CFG["split_ms"]
END = CFG["end_ms"]
IDENTITY = [
    "trade_id",
    "group_id",
    "symbol",
    "side",
    "entry_ms",
    "entry",
    "stop",
    "risk",
]
OUTCOME = [
    "exit_ms",
    "exit_price",
    "reason",
    "ambiguous",
    "end_censored",
    "gap_censored",
    "gross_r",
    "fee_r",
    "net_r",
    "peak_r",
    "funding_covered",
    "real_funding_cost_bp",
    "funding_n_events",
]


def population(signals, controls):
    """Retain only supported signals and their frozen controls."""
    s = signals[
        signals.has_support.astype(bool)
        & signals.btc_4h_green.astype(bool)
        & signals.scenario.eq("R2_right_rebreak")
        & signals.exit_arm.eq("tp3r_240h")
        & signals.path_mode.eq("OHLC")
        & signals.kind.eq("signal")
    ].copy()
    if s.group_id.duplicated().any() or s.trade_id.duplicated().any():
        raise ValueError("Duplicate signal")
    c = controls[controls.group_id.isin(s.group_id)].copy()
    if c.trade_id.duplicated().any() or set(s.trade_id) & set(c.trade_id):
        raise ValueError("Duplicate trade")
    linked = c.merge(
        s[["group_id", "symbol", "entry_ms", "vol_bin"]],
        on="group_id",
        suffixes=("", "_s"),
        validate="m:1",
    )
    a, b = linked.entry_ms, linked.entry_ms_s
    if not (
        linked.symbol.eq(linked.symbol_s).all()
        and linked.control_vol_bin.eq(linked.vol_bin).all()
        and ((a < CUT) == (b < CUT)).all()
        and ((a // (6 * H)) % 4 == (b // (6 * H)) % 4).all()
        and (a - b).abs().between(12 * H, 720 * H).all()
        and c.side.eq(1).all()
        and s.side.eq(1).all()
    ):
        raise ValueError("Frozen matching drift")
    c["split"] = np.where(c.entry_ms < CUT, "IS", "OOS")
    s["role"], c["role"] = "signal", "control"
    return pd.concat([s, c], ignore_index=True)


def horizon_reason(entry, times5, times1):
    """Check the complete permitted window without inspecting future prices."""
    cutoff = CUT if entry < CUT else END
    if entry + HOLD > cutoff:
        return "crosses_period_end"
    i = int(np.searchsorted(times5, entry))
    j = int(np.searchsorted(times5, entry + HOLD))
    if (
        i >= len(times5)
        or j >= len(times5)
        or times5[i] != entry
        or times5[j] != entry + HOLD
        or j - i != HOLD // M5
        or np.any(np.diff(times5[i : j + 1]) != M5)
    ):
        return "incomplete_5m"
    a = int(np.searchsorted(times1, entry))
    b = int(np.searchsorted(times1, entry + HOLD))
    if (
        a >= len(times1)
        or b >= len(times1)
        or times1[a] != entry
        or times1[b] != entry + HOLD
        or b - a != HOLD // H
        or np.any(np.diff(times1[a : b + 1]) != H)
    ):
        return "incomplete_1h"
    return "complete"


def complete_groups(rows):
    """Exclude an entire matched group if any member lacks the full window."""
    complete = rows.groupby("group_id").window_reason.transform(
        lambda x: x.eq("complete").all()
    )
    if "role" in rows:
        matched = rows.role.eq("control").groupby(rows.group_id).transform("any")
        complete &= matched
    return complete


def reuse_cloud(entries, ledger):
    """Join by unique trade identity and verify the exact original entry."""
    cloud = ledger[
        ledger.exit_arm.eq("h1_cloud_240h") & ledger.path_mode.eq("NA_NO_TP")
    ]
    if cloud.trade_id.duplicated().any():
        raise ValueError("Duplicate original cloud trade")
    cloud = cloud.set_index("trade_id")
    original = entries[entries.match_origin.ne("new")].copy()
    if not original.trade_id.isin(cloud.index).all():
        raise ValueError("Missing original cloud trade")
    if original.empty:
        return pd.DataFrame(columns=["trade_id"] + OUTCOME)
    matched = cloud.loc[original.trade_id].reset_index()
    original = original.set_index("trade_id").loc[matched.trade_id].reset_index()
    verify_identity(original, matched)
    return matched[["trade_id"] + OUTCOME]


def verify_identity(a, b):
    """The two exits must have identical direction, entry, stop and risk."""
    for col in IDENTITY:
        if col in ("entry", "stop", "risk"):
            ok = np.allclose(a[col], b[col], rtol=1e-12, atol=1e-14)
        else:
            ok = np.array_equal(a[col].to_numpy(), b[col].to_numpy())
        if not ok:
            raise ValueError(f"Entry mismatch in {col}")


def verify_fee(rows, arm):
    gross = (rows.exit_price - rows.entry) / rows.risk
    exit_fee = np.where((rows.reason == 4) & (arm == "tp3r"), 0.0002, 0.0005)
    fee = (rows.entry * 0.0005 + rows.exit_price * exit_fee) / rows.risk
    if not (
        np.allclose(gross, rows.gross_r, rtol=0, atol=1e-7)
        and np.allclose(fee, rows.fee_r, rtol=0, atol=1e-7)
        and np.allclose(gross - fee, rows.net_r, rtol=0, atol=1e-7)
    ):
        raise ValueError(f"Fee or return mismatch in {arm}")


def cost_r(rows, slip, funding, arm):
    """Apply the prior study's market-fill slippage convention."""
    risk_bp = rows.risk / rows.entry * 10000
    market_exit = (
        ~rows.reason.eq(4) if arm == "tp3r" else np.ones(len(rows), dtype=bool)
    )
    drag = slip * (1 + np.asarray(market_exit, dtype=int))
    if funding:
        drag = drag + rows.real_funding_cost_bp.to_numpy(float)
    return rows.net_r.to_numpy(float) - drag / np.maximum(risk_bp.to_numpy(float), 1.0)


def weekly_interval(frame, column, draws, seed):
    """Bootstrap paired differences by UTC entry week with trade weights."""
    if frame.empty:
        return (np.nan, np.nan, 0)
    week = (frame.entry_ms.to_numpy(np.int64) + 3 * 24 * H) // (7 * 24 * H)
    u, inverse = np.unique(week, return_inverse=True)
    if len(u) < 2:
        return (np.nan, np.nan, len(u))
    sums = np.bincount(inverse, weights=frame[column].to_numpy(float))
    counts = np.bincount(inverse)
    rng = np.random.default_rng(seed)
    samples = rng.integers(0, len(u), (draws, len(u)))
    values = sums[samples].sum(axis=1) / counts[samples].sum(axis=1)
    lo, hi = np.quantile(values, [0.025, 0.975])
    return float(lo), float(hi), len(u)


def continuation(frame):
    """Classify only targets reached strictly before the cloud exit bar.

    Equal 5m timestamps cannot establish the ordering of the two exits.
    The comparison uses actual gross returns and the tick-rounded target.
    """
    if frame.empty:
        return pd.Series(dtype=object, index=frame.index)
    reached = frame.reason_tp3r.eq(4)
    before = reached & frame.exit_ms_tp3r.lt(frame.exit_ms_cloud)
    same = reached & frame.exit_ms_tp3r.eq(frame.exit_ms_cloud)
    diff = frame.gross_r_cloud - frame.gross_r_tp3r
    result = pd.Series("no_3r_before_cloud", index=frame.index, dtype=object)
    result.loc[same] = "same_5m_bar"
    result.loc[before & (diff < -1e-8)] = "gave_back"
    result.loc[before & (diff > 1e-8)] = "continued"
    result.loc[before & (diff.abs() <= 1e-8)] = "equal"
    return result


def worker(task):
    sym, tick, dec, rows, ledger, fund_months = task
    old = r2.original()
    z5 = np.load(SHARED / "data_5m" / f"{sym}.npz")
    m5 = z5["ts"] + M5 <= END
    ts5 = z5["ts"][m5]
    times5 = ts5 + M5
    o, h, l, c = old.lt.snap_ohlc_to_tick(
        z5["open"][m5], z5["high"][m5], z5["low"][m5], z5["close"][m5], tick, dec
    )
    z1 = np.load(SHARED / "data_1h" / f"{sym}.npz")
    m1 = z1["ts"] + H <= END
    ts1 = z1["ts"][m1]
    times1 = ts1 + H
    _, _, _, close1 = old.lt.snap_ohlc_to_tick(
        z1["open"][m1], z1["high"][m1], z1["low"][m1], z1["close"][m1], tick, dec
    )
    rows = rows.copy()
    rows["window_reason"] = [
        horizon_reason(int(t), times5, times1) for t in rows.entry_ms
    ]
    rows["included"] = complete_groups(rows)
    kept = rows[rows.included].copy()
    if kept.empty:
        return (
            pd.DataFrame(),
            rows[["trade_id", "group_id", "role", "window_reason", "included"]],
            0,
        )
    ix = np.searchsorted(times5, kept.entry_ms.to_numpy(np.int64))
    if not (
        np.array_equal(times5[ix], kept.entry_ms.to_numpy(np.int64))
        and np.allclose(c[ix], kept.entry, rtol=1e-12, atol=1e-14)
        and np.allclose(kept.entry - kept.stop, kept.risk, rtol=1e-12, atol=1e-14)
    ):
        raise ValueError(f"Price or clock drift: {sym}")
    verify_fee(kept, "tp3r")
    cloud = reuse_cloud(kept, ledger)
    new = kept[kept.match_origin.eq("new")].copy()
    if not new.empty:
        ix = np.searchsorted(times5, new.entry_ms.to_numpy(np.int64))
        blocks = np.r_[0, np.cumsum(np.diff(ts5) != M5)]
        new["entry_i"], new["block"] = ix, blocks[ix]
        new["target_price"] = [
            old.lt.align_tick(float(e + 3 * risk), tick, dec, "ceil")
            for e, risk in zip(new.entry, new.risk)
        ]
        bull = old.lt.compute_segmented_ema(
            ts1, close1, H, 20
        ) > old.lt.compute_segmented_ema(ts1, close1, H, 50)
        directions = {int(t): (1.0 if bool(v) else -1.0) for t, v in zip(times1, bull)}
        hour_dir = np.array([directions.get(int(t), 0.0) for t in times5], dtype=float)
        native = old._run_nautilus_blocks(
            times5,
            o,
            h,
            l,
            c,
            hour_dir,
            blocks,
            new,
            old.STRUCT_POLICY,
            tick,
            execution_minutes=5,
            max_hold_bars=240 * 12,
        )
        if len(native) != len(new) or set(native.trade_id) != set(new.trade_id):
            raise ValueError(f"Missing native cloud fills: {sym}")
        fpath = SHARED / "funding_index" / f"{sym}.npz"
        if fpath.exists():
            f = np.load(fpath)
            ft, fr, fm = f["times"], f["rates"], set(fund_months)
        else:
            ft, fr, fm = np.empty(0, dtype=np.int64), np.empty(0), set()
        fund = [
            old.lt.compute_trade_real_funding_bp(
                int(r.entry_ms), int(r.exit_ms), 1, ft, fr, fm
            )
            for r in native.itertuples(index=False)
        ]
        native[["funding_covered", "real_funding_cost_bp", "funding_n_events"]] = (
            pd.DataFrame(fund, index=native.index)
        )
        cloud = pd.concat([cloud, native[["trade_id"] + OUTCOME]], ignore_index=True)
    if cloud.trade_id.duplicated().any() or set(cloud.trade_id) != set(kept.trade_id):
        raise ValueError(f"Cloud pairing mismatch: {sym}")
    merged = kept[
        IDENTITY
        + ["role", "reason", "split", "match_origin"]
        + [c for c in OUTCOME if c != "reason"]
    ].merge(cloud, on="trade_id", suffixes=("_tp3r", "_cloud"), validate="1:1")
    merged = merged.rename(columns={"reason": "reason_tp3r"})
    verify_fee(merged.rename(columns={f"{c}_tp3r": c for c in OUTCOME}), "tp3r")
    verify_fee(merged.rename(columns={f"{c}_cloud": c for c in OUTCOME}), "cloud")
    for arm in ("tp3r", "cloud"):
        if not (
            (merged[f"exit_ms_{arm}"] >= merged.entry_ms).all()
            and (merged[f"exit_ms_{arm}"] <= merged.entry_ms + HOLD).all()
            and merged[f"end_censored_{arm}"].eq(0).all()
            and merged[f"gap_censored_{arm}"].eq(0).all()
        ):
            raise ValueError(f"Censored or invalid complete-window fill: {sym}")
    merged["continuation"] = continuation(merged)
    return (
        merged,
        rows[["trade_id", "group_id", "role", "window_reason", "included"]],
        len(new),
    )


def summarize(trades):
    """Weight signals equally and average each signal's own matched controls."""
    pairs, stats, transitions = [], [], []
    for slip in (0, 10):
        for funding in (False, True):
            t = trades.copy()
            if funding:
                covered = t.funding_covered_tp3r.astype(
                    bool
                ) & t.funding_covered_cloud.astype(bool)
                ok = covered.groupby(t.group_id).transform("all")
                t = t[ok].copy()
            if t.empty:
                continue
            for arm in ("tp3r", "cloud"):
                x = t[
                    [
                        f"reason_{arm}",
                        f"net_r_{arm}",
                        f"real_funding_cost_bp_{arm}",
                        "entry",
                        "risk",
                    ]
                ].rename(
                    columns={
                        f"reason_{arm}": "reason",
                        f"net_r_{arm}": "net_r",
                        f"real_funding_cost_bp_{arm}": "real_funding_cost_bp",
                    }
                )
                t[f"r_{arm}"] = cost_r(x, slip, funding, arm)
            s = t[t.role.eq("signal")][
                ["group_id", "symbol", "entry_ms", "split", "r_tp3r", "r_cloud"]
            ].rename(columns={"r_tp3r": "signal_tp3r", "r_cloud": "signal_cloud"})
            c = (
                t[t.role.eq("control")]
                .groupby("group_id")
                .agg(
                    control_tp3r=("r_tp3r", "mean"),
                    control_cloud=("r_cloud", "mean"),
                    n_controls=("r_tp3r", "size"),
                )
                .reset_index()
            )
            p = s.merge(c, on="group_id", validate="1:1")
            p["signal_delta"] = p.signal_cloud - p.signal_tp3r
            p["control_delta"] = p.control_cloud - p.control_tp3r
            p["excess_tp3r"] = p.signal_tp3r - p.control_tp3r
            p["excess_cloud"] = p.signal_cloud - p.control_cloud
            p["excess_delta"] = p.excess_cloud - p.excess_tp3r
            p["slip_bp"], p["funding"] = slip, funding
            pairs.append(p)
            for period in ("IS", "OOS", "FULL"):
                q = p if period == "FULL" else p[p.split.eq(period)]
                if q.empty:
                    continue
                row = {
                    "split": period,
                    "slip_bp": slip,
                    "funding": funding,
                    "n": len(q),
                    "n_controls": int(q.n_controls.sum()),
                    "n_symbols": q.symbol.nunique(),
                }
                included = t[t.group_id.isin(q.group_id)]
                for arm in ("tp3r", "cloud"):
                    for role, group in included.groupby("role"):
                        row[f"{role}_{arm}_gross"] = (
                            group.groupby("group_id")[f"gross_r_{arm}"].mean().mean()
                        )
                        row[f"{role}_{arm}_expiry_n"] = int(
                            group[f"reason_{arm}"].eq(0).sum()
                        )
                for col in (
                    "signal_tp3r",
                    "signal_cloud",
                    "control_tp3r",
                    "control_cloud",
                    "excess_tp3r",
                    "excess_cloud",
                    "signal_delta",
                    "control_delta",
                    "excess_delta",
                ):
                    row[col] = q[col].mean()
                for col in ("signal_delta", "control_delta", "excess_delta"):
                    lo, hi, weeks = weekly_interval(
                        q, col, CFG["bootstrap_draws"], CFG["seed"]
                    )
                    row[f"{col}_ci_low"], row[f"{col}_ci_high"] = lo, hi
                    row["n_weeks"] = weeks
                    row[f"{col}_without_top5"] = (
                        q[col].sort_values(ascending=False).iloc[5:].mean()
                        if len(q) > 5
                        else np.nan
                    )
                for col in ("signal_tp3r", "signal_cloud"):
                    r = q[col]
                    row[f"{col}_win_pct"] = 100 * r.gt(0).mean()
                    row[f"{col}_median"] = r.median()
                    row[f"{col}_worst"] = r.min()
                    row[f"{col}_without_top5"] = (
                        r.sort_values(ascending=False).iloc[5:].mean()
                        if len(r) > 5
                        else np.nan
                    )
                stats.append(row)
    if not pairs:
        raise ValueError("No complete matched groups")
    for period in ("IS", "OOS", "FULL"):
        t = trades if period == "FULL" else trades[trades.split.eq(period)]
        for role, g in t.groupby("role"):
            for category, v in g.groupby("continuation"):
                transitions.append(
                    {
                        "split": period,
                        "role": role,
                        "category": category,
                        "n": len(v),
                        "mean_cloud_gross_r": v.gross_r_cloud.mean(),
                        "mean_tp3r_gross_r": v.gross_r_tp3r.mean(),
                        "mean_cloud_minus_tp3r_gross_r": (
                            v.gross_r_cloud - v.gross_r_tp3r
                        ).mean(),
                    }
                )
    return (
        pd.concat(pairs, ignore_index=True),
        pd.DataFrame(stats),
        pd.DataFrame(transitions),
    )


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def run():
    signals = pd.read_parquet(PRIOR / "signals.parquet")
    controls = pd.read_parquet(PRIOR / "controls.parquet")
    ledger = pd.read_parquet(LEDGER)
    entries = population(signals, controls)
    manifest = pd.read_csv(SHARED / "universe_manifest.csv").set_index("symbol")
    funding = json.loads((SHARED / "funding_coverage.json").read_text())
    tasks = []
    for sym, g in entries.groupby("symbol", sort=True):
        m = manifest.loc[sym]
        tasks.append(
            (
                sym,
                float(m.tick),
                int(m.dec),
                g,
                ledger[ledger.symbol.eq(sym)],
                funding.get(sym, []),
            )
        )
    with ProcessPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(worker, tasks, chunksize=1))
    trades = pd.concat([x[0] for x in results], ignore_index=True)
    audit = pd.concat([x[1] for x in results], ignore_index=True)
    if len(trades) != int(audit.included.sum()) or trades.trade_id.duplicated().any():
        raise ValueError("Trade/audit mismatch")
    pairs, stats, transition = summarize(trades)
    for name, frame in (("trades", trades), ("window_audit", audit), ("paired", pairs)):
        frame.to_parquet(EXP / f"{name}.parquet", index=False)
    stats.to_csv(EXP / "statistics.csv", index=False)
    transition.to_csv(EXP / "continuation.csv", index=False)
    files = [
        "config.json",
        "trades.parquet",
        "window_audit.parquet",
        "paired.parquet",
        "statistics.csv",
        "continuation.csv",
    ]
    record = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "command": "/Users/zhangzc/.local/bin/nautilus-python -m yoyo.research_workspace.rebreak_exit --run",
        "python": platform.python_version(),
        "pandas": pd.__version__,
        "numpy": np.__version__,
        "builder_sha256": digest(Path(__file__)),
        "input_sha256": {
            str(p.relative_to(ROOT)): digest(p)
            for p in (PRIOR / "signals.parquet", PRIOR / "controls.parquet", LEDGER)
        },
        "sha256": {name: digest(EXP / name) for name in files},
        "counts": {
            "candidate_signals": int(entries.role.eq("signal").sum()),
            "candidate_controls": int(entries.role.eq("control").sum()),
            "complete_signals": int(trades.role.eq("signal").sum()),
            "complete_controls": int(trades.role.eq("control").sum()),
            "reused_cloud": len(trades) - sum(x[2] for x in results),
            "new_cloud": sum(x[2] for x in results),
            "funding_complete_groups": int(
                (
                    trades.funding_covered_tp3r.astype(bool)
                    & trades.funding_covered_cloud.astype(bool)
                )
                .groupby(trades.group_id)
                .all()
                .sum()
            ),
        },
        "training_eligible": False,
        "production_eligible": False,
    }
    (EXP / "checks.json").write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps(record["counts"]))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", action="store_true")
    if parser.parse_args().run:
        run()
    else:
        print("Use --run to execute the registered comparison.")


if __name__ == "__main__":
    main()
