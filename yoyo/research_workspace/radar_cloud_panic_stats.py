"""Weekly-cluster summaries for the frozen cloud-contact and panic-retest studies.

Each event is paired to its own randomly drawn same-coin controls. M4 first
averages selected coins within each BTC episode, then weights episodes equally.
Bootstrap units are UTC weeks, preserving concurrent coin outcomes.
"""

from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from yoyo.research_workspace import radar_cloud_panic as study

DAY = 24 * study.H
REPLICATES = 4999


def week(times):
    return (np.asarray(times, dtype=np.int64) // DAY + 3) // 7


def interval(frame, value, seed=study.SEED):
    """Percentile interval of a mean, resampling complete UTC weeks."""
    if frame.empty:
        return None
    sums = frame.groupby("week")[value].agg(["sum", "count"])
    a = sums.to_numpy(float)
    rng = np.random.default_rng(seed)
    draw = rng.integers(0, len(a), size=(REPLICATES, len(a)))
    samples = a[draw, 0].sum(axis=1) / a[draw, 1].sum(axis=1)
    return [float(x) for x in np.quantile(samples, [0.025, 0.975])]


def contrast(frame, value, positive, baseline):
    """Difference of group means with shared weekly resamples."""
    a = frame[frame.group.isin([positive, baseline])]
    if not {positive, baseline}.issubset(set(a.group)):
        return None
    weeks = sorted(a.week.unique())
    sums = (
        a.pivot_table(index="week", columns="group", values=value, aggfunc="sum")
        .reindex(weeks)
        .fillna(0)
    )
    counts = (
        a.pivot_table(index="week", columns="group", values=value, aggfunc="count")
        .reindex(weeks)
        .fillna(0)
    )
    s = sums[[positive, baseline]].to_numpy(float)
    n = counts[[positive, baseline]].to_numpy(float)
    rng = np.random.default_rng(study.SEED)
    draw = rng.integers(0, len(weeks), size=(REPLICATES, len(weeks)))
    den = n[draw].sum(axis=1)
    good = (den > 0).all(axis=1)
    means = s[draw].sum(axis=1)[good] / den[good]
    return {
        "difference": float(
            a[a.group == positive][value].mean() - a[a.group == baseline][value].mean()
        ),
        "ci95": [
            float(x) for x in np.quantile(means[:, 0] - means[:, 1], [0.025, 0.975])
        ],
        "valid_resamples": int(good.sum()),
        "weeks": len(weeks),
    }


def event_table(out):
    events = pd.read_parquet(out / "events.parquet").reset_index()
    paths = pd.read_parquet(out / "paths.parquet")
    fills = pd.read_parquet(out / "fills.parquet")
    joined = paths.merge(fills, on=study.KEY, how="left", validate="many_to_one")
    if joined.net_bp.isna().any() or joined.duplicated(["event_id", "draw"]).any():
        raise ValueError("Missing or duplicate native paths")
    observed = joined[joined.draw == 0][["event_id", "gross_bp", "net_bp"]]
    controls = (
        joined[joined.draw > 0]
        .groupby("event_id")
        .agg(control_net=("net_bp", "mean"), control_n=("net_bp", "size"))
    )
    events = events.merge(observed, on="event_id", how="left", validate="one_to_one")
    events = events.merge(controls, on="event_id", how="left", validate="one_to_one")
    events["paired_net"] = events.net_bp - events.control_net
    events["win"] = (events.net_bp > 0).astype(float).where(events.net_bp.notna())
    events["week"] = week(events.decision_ms)
    return events, paths, fills


def summarize(name):
    out = study.OUTS[name]
    events, paths, fills = event_table(out)
    result = {
        "study": name,
        "units": "basis points per independent long",
        "bootstrap_replicates": REPLICATES,
        "cluster": "UTC Monday weeks, anchored at signal decision",
        "events": len(events),
        "selected": int(events.selected.sum()),
        "paths": len(paths),
        "unique_native_trades": len(fills),
        "periods": {},
    }
    for period in ("early", "late", "all"):
        e = events if period == "all" else events[events.segment == period]
        valid = e[e.net_bp.notna()].copy()
        paired = valid[valid.paired_net.notna()].copy()
        groups = {}
        for label, g in e.groupby("group", sort=True):
            v = valid[valid.group == label]
            p = paired[paired.group == label]
            if name == "m4":
                # Each market episode receives equal weight regardless of group size.
                v = v.groupby(["decision_ms", "week"], as_index=False)[
                    ["net_bp", "gross_bp", "win"]
                ].mean()
                p = p.groupby(["decision_ms", "week"], as_index=False)[
                    ["paired_net", "control_net"]
                ].mean()
            groups[label] = {
                "population_events": len(g),
                "selected": int(g.selected.sum()),
                "native_signals": int(g.net_bp.notna().sum()),
                "paired_signals": int(g.paired_net.notna().sum()),
                "units_in_mean": len(v),
                "weeks": int(v.week.nunique()),
                "gross_bp": float(v.gross_bp.mean()) if len(v) else None,
                "net_bp": float(v.net_bp.mean()) if len(v) else None,
                "win_rate": float(v.win.mean()) if len(v) else None,
                "net_ci95": interval(v, "net_bp") if len(v) else None,
                "paired_units": len(p),
                "control_net_bp": float(p.control_net.mean()) if len(p) else None,
                "paired_net_bp": float(p.paired_net.mean()) if len(p) else None,
                "paired_ci95": interval(p, "paired_net") if len(p) else None,
            }
        direct = {}
        if name == "m3":
            for group in ("2", "3+"):
                direct[group + "_vs_1"] = {
                    k: contrast(paired, k, group, "1") for k in ("net_bp", "paired_net")
                }
        else:
            # Pair groups within each market episode before the weekly bootstrap.
            for col in ("net_bp", "paired_net"):
                z = (
                    (valid if col == "net_bp" else paired)
                    .groupby(["decision_ms", "week", "group"])[col]
                    .mean()
                    .unstack("group")
                )
                if {"higher", "not_higher"}.issubset(z.columns):
                    z = z.dropna(subset=["higher", "not_higher"]).reset_index()
                    z["difference"] = z.higher - z.not_higher
                    direct[col] = {
                        "episodes": len(z),
                        "difference": float(z.difference.mean()) if len(z) else None,
                        "ci95": interval(z, "difference") if len(z) else None,
                    }
        result["periods"][period] = {"groups": groups, "direct_contrasts": direct}
    result["sha256"] = {
        f: study.sha(out / f)
        for f in (
            "config.json",
            "inputs.json",
            "events.parquet",
            "paths.parquet",
            "fills.parquet",
        )
    }
    study.dump(out / "summary.json", result)
    print("Wrote", out / "summary.json")


if __name__ == "__main__":
    summarize(sys.argv[1])
