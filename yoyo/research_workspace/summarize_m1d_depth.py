"""Audit retest-depth changes using shared outcomes and joint week blocks.

Orders with no random match retain their observed R but never contribute to
an excess estimate. Compare first-trigger timestamps only on shared events.
"""
from __future__ import annotations

import hashlib
import json

import numpy as np
import pandas as pd

from yoyo.research_workspace.m1d_depth import CFG, KEY, OUT
from yoyo.research_workspace.summarize_m1d_body import metrics, with_controls

BASE = CFG["baseline"]
ARMS = CFG["depths_pct"]


def intervals(frame, weeks, seed, draws=10000):
    """Resample all arms together. Weight a sampled week by its original fill count."""
    n = len(weeks)
    weights = np.random.default_rng(seed).multinomial(n, np.full(n, 1/n), size=draws).astype(float)
    estimates = {}
    for d in ARMS:
        g = frame[frame.depth == d]
        agg = g.groupby("week_key").agg(total=("net_r","sum"), count=("net_r","size"),
                                        excess=("excess","sum"), matched=("excess","count"))
        weekly = agg.reindex(weeks, fill_value=0).to_numpy(dtype=float)
        r, count, ex, matched = np.einsum("ij,jk->ki", weights, weekly)
        if not np.isfinite([r, count, ex, matched]).all():
            raise ValueError("Non-finite bootstrap aggregate")
        if (count == 0).any() or (matched == 0).any():
            raise ValueError("Missing observations in bootstrap sample")
        estimates[d] = np.stack([r/count, r/n, ex/matched])

    def bounds(x, alpha=.05):
        return np.quantile(x, [alpha/2, 1-alpha/2]).tolist()

    results = {}
    for d in ARMS:
        mean, week, excess = estimates[d] - estimates[BASE]
        results[d] = dict(net95=bounds(estimates[d][0]), excess95=bounds(estimates[d][2]),
                          delta_net95=bounds(mean), delta_net975=bounds(mean, .025),
                          delta_week95=bounds(week), delta_excess95=bounds(excess))
    return results


def attribute(frame, alternative):
    """Partition a paired change into new, lost, retimed and identical entries."""
    a, b = [frame[frame.depth == d].set_index(KEY)
            for d in (alternative, BASE)]
    if not a.index.is_unique or not b.index.is_unique:
        raise ValueError("Duplicate symbol/week for one retest depth")
    both = a.index.intersection(b.index)
    same = a.loc[both].pair == b.loc[both].pair
    shifted = both[~same]
    if not (a.loc[shifted].entry_ms < b.loc[shifted].entry_ms).all():
        raise ValueError("Shallower trigger unexpectedly later")
    groups = dict(same=a.loc[both[same]], added=a.loc[a.index.difference(b.index)],
                  lost=b.loc[b.index.difference(a.index)], earlier=a.loc[shifted],
                  later_baseline=b.loc[shifted])
    delta = (groups["added"].net_r.sum() - groups["lost"].net_r.sum()
             + groups["earlier"].net_r.sum() - groups["later_baseline"].net_r.sum())
    np.testing.assert_allclose(delta, a.net_r.sum()-b.net_r.sum(), atol=1e-9)
    return {k:v.reset_index() for k,v in groups.items()}


def report(g):
    return dict(**metrics(g), matched_n=g.ctrl.count(), median_minutes=((g.entry_ms-g.confirm_close_ms)/60000).median())


def depth_at_first_close(fills):
    """Classify edge entries using only thresholds met at that same first close.

    All arms use the same rejection, price and geometry. A deeper order with
    a later timestamp is not evidence of penetration at the edge decision.
    """
    entries = fills[fills.depth == 0].copy()
    entries["depth_reached"] = entries.pair.map(fills.groupby("pair").depth.max())
    if not set(entries[entries.depth_reached == 30].pair).issubset(fills[fills.depth == 10].pair):
        raise ValueError("Non-nested penetration at a shared rejection")
    return entries


def summarize(prefix=""):
    paths = [OUT/f"{prefix}{name}_632.parquet" for name in ("signals","fills","controls")]
    s, f, c = map(pd.read_parquet, paths)
    if (len(s) != 3*15938 or s.duplicated(KEY+["depth"]).any()
            or len(f) != (s.status=="fill").sum() or f.duplicated(KEY+["depth"]).any()):
        raise ValueError("Event counts do not reconcile")
    if set(c.pair) - set(f.pair):
        raise ValueError("Unknown control pair")
    t = with_controls(f, c, CFG["source_time_ms"][1], allow_unmatched=True)
    summary = dict(experiment_id=CFG["experiment_id"], config="config.json",
                   touch="Integer tick comparison" if prefix else "Frozen v0.1 float comparison",
                   parent=CFG["parent"], units="Independent initial risk units. Fees included. No portfolio.",
                   intervals="Paired NY weeks with eligible events. Differences are alternative minus 30 percent. 10000 draws.",
                   controls="Two matched draws if available, equal weight per observed order. Unmatched excluded from excess only.",
                   sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
                   archive=t.drop_duplicates("pair").native_source.value_counts().to_dict(),
                   distinct_orders=t.pair.nunique(), control_draws=len(c),
                   unmatched=len(set(t.pair)-set(c.pair)), single_draw=int((c.groupby("pair").size()==1).sum()),
                   splits={})
    rows, components, yearly, first = [], [], [], []
    for part in ("IS","OOS","FULL"):
        signals = s if part == "FULL" else s[s.split == part]
        fills = t if part == "FULL" else t[t.split == part]
        weeks = sorted(signals.week_key.unique())
        ci = intervals(fills, weeks, CFG["seed"])
        summary["splits"][part] = dict(eligible_weeks=len(weeks), bootstrap=ci)
        for reached, sample in depth_at_first_close(fills).groupby("depth_reached"):
            first.append(dict(split=part, year="all", depth_floor=reached, **report(sample)))
            if part != "FULL":
                for year, group in sample.groupby("year"):
                    first.append(dict(split=part, year=year, depth_floor=reached, **report(group)))
        for d in ARMS:
            g = fills[fills.depth == d]
            h = signals[signals.depth == d]
            rows.append(dict(split=part, depth=d, candidates=len(h), touched=h.touch.sum(),
                             rejected=h.rejected.sum(), risk_rejects=(h.status=="entry_geometry").sum(),
                             r_per_week=g.net_r.sum()/len(weeks), **report(g)))
            if part != "FULL":
                for year, sample in g.groupby("year"):
                    yearly.append(dict(split=part, year=year, depth=d, **report(sample)))
            if d == BASE:
                continue
            for label, sample in attribute(fills, d).items():
                values = report(sample) if len(sample) else dict(n=0, total_r=0.)
                components.append(dict(split=part, depth=d, group=label, **values))
    summary["comparison"] = pd.DataFrame(rows).to_dict("records")
    if prefix:
        summary["first_close"] = "Exploratory only. Max depth threshold already met at the edge rejection. Ignore later retests."
        pd.DataFrame(first).to_csv(OUT/"ticks_first_close_632.csv", index=False, float_format="%.8f")
    for title, table in (("comparison",rows), ("attribution",components), ("yearly",yearly)):
        pd.DataFrame(table).to_csv(OUT/f"{prefix}{title}_632.csv", index=False, float_format="%.8f")
    (OUT/f"{prefix}summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False)+"\n")


if __name__ == "__main__":
    summarize()
    if (OUT/"ticks_fills_632.parquet").exists():
        summarize("ticks_")
