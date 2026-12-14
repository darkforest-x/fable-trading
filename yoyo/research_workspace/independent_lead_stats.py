"""Evaluate frozen OKX warning ranks, timing controls and breadth pairs.

The launch census is independent of alert eligibility. Rates use complete
clocks, coverage uses unique launches with a full preceding day of in-split
warning times. The price-extrema labels do not determine trade fills.
"""

from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from yoyo.research_workspace import independent_breadth as broad
from yoyo.research_workspace import independent_lead as lead
from yoyo.research_workspace.independent_lead import (
    KEY,
    OUT,
    SCORES,
    H,
    flagged,
    parent,
    sha,
)
from yoyo.research_workspace.m3_turnover_stats import auc, rnd

PAIR = ["source", "segment", "symbol", "origin_ms"]
METRICS = [
    "target",
    "hit",
    "adverse",
    "gross_bp",
    "net_bp",
    "fee_bp",
    "slip10_bp",
    "win",
]


def week(t):
    local = (
        pd.to_datetime(t, unit="ms", utc=True)
        .dt.tz_convert(parent.NY)
        .dt.tz_localize(None)
    )
    return local.dt.to_period("W-SUN").astype(str)


def ci(x, y, cfg):
    """Resample complete NY signal weeks, weighting the observations in them."""
    grouped = (
        pd.DataFrame({"week": x.week.to_numpy(), "v": np.asarray(y, dtype=float)})
        .groupby("week")
        .v.agg(["sum", "size"])
        .to_numpy()
    )
    if len(grouped) < 2:
        return None
    ids = np.random.default_rng(cfg["seed"]).integers(
        len(grouped), size=(cfg["replicates"], len(grouped))
    )
    sample = grouped[ids].sum(axis=1)
    return list(map(rnd, np.quantile(sample[:, 0] / sample[:, 1], [0.025, 0.975])))


def join(path):
    a = pd.read_parquet(path / "events.parquet")
    tape = pd.read_parquet(path / "fills.parquet")
    ratio = tape.exit_price / tape.entry_price
    if not (
        tape.entry_ms.eq(tape.decision_ms + H).all()
        and tape.exit_ms.eq(tape.entry_ms + 24 * H).all()
        and np.allclose(tape.gross_bp, (ratio - 1) * 10000, atol=0.001)
        and np.allclose(tape.fee_bp, 5 * (1 + ratio), atol=0.001)
        and np.allclose(tape.net_bp, tape.gross_bp - tape.fee_bp, atol=0.001)
    ):
        raise ValueError("Bad native entry, horizon, notional, or fee")
    tape["slip10_bp"] = tape.net_bp - 10 * (1 + ratio)
    tape["win"] = (tape.net_bp > 0).astype(float)
    keys = lead.required(a) if path == OUT else a[KEY].drop_duplicates()
    if not (
        len(keys) == len(tape) == len(tape.merge(keys, on=KEY, validate="one_to_one"))
    ):
        raise ValueError("Unexpected fills")
    a = a.merge(tape, on=KEY, how="left", validate="many_to_one")
    a["week"] = week(a.decision_ms)
    if a.duplicated(PAIR + ["control"]).any():
        raise ValueError("Duplicate pair")
    return a, {
        "unique_clocks": len(tape),
        "reused": int(tape.reused.sum()),
        "new": int((~tape.reused).sum()),
    }


def rates(x):
    if not x[METRICS].notna().all().all():
        raise ValueError("Missing economic measure")
    return {
        "n": len(x),
        "successes": int(x.target.sum()),
        "high_hits": int(x.hit.sum()),
        "down_5": int(x.adverse.sum()),
        "false_alerts": int((x.target == 0).sum()),
        "worst_bp": rnd(x.net_bp.min()),
        "median_bp": rnd(x.net_bp.median()),
        **{k: rnd(x[k].mean()) for k in METRICS},
    }


def pairs(x, ctrl, breadth=False):
    cfg = broad.CFG if breadth else lead.CFG
    y = x[PAIR].merge(ctrl, on=PAIR, validate="one_to_one")
    p = y[PAIR].merge(x, on=PAIR, validate="one_to_one")
    gap = (p.decision_ms - y.decision_ms).abs()
    if not (
        len(p) > 0
        and gap.between(26 * H, 720 * H).all()
        and p.bucket.eq(y.bucket).all()
        and (p.decision_ms // (6 * H) % 4 == y.decision_ms // (6 * H) % 4).all()
        and p.breadth.le(0.1).all()
        and p.setup.all()
    ):
        raise ValueError("Unmatched clock or volatility")
    if breadth:
        if not (
            y.breadth.gt(0.10).all()
            and p.day.ge(0).eq(y.day.ge(0)).all()
            and p.median_day.le(0.02 + 1e-12).eq(y.median_day.le(0.02 + 1e-12)).all()
        ):
            raise ValueError("Market comparison drift")
    elif not (y.breadth.le(0.1).all() and y.base.all() and not y.short.any()):
        raise ValueError("Control is not a calm non-breakout")
    out = {
        "paired": rates(p),
        "control": rates(y),
        "unmatched": len(x) - len(p),
        "distinct_controls": len(y.drop_duplicates(KEY)),
        "weeks": int(p.week.nunique()),
    }
    for k in ("target", "hit", "net_bp", "adverse"):
        delta = p[k].astype(float) - y[k].astype(float)
        out[k + "_delta"] = rnd(delta.mean())
        out[k + "_delta_ci95"] = ci(p, delta, cfg)
    return out


def rank_null(x, k):
    """Random selection with the same number of alerts per coin and RV bucket."""
    mask = flagged(x, k)
    blocks = (
        x.assign(on=mask)
        .groupby(["symbol", "bucket"])
        .agg(n=("target", "size"), m=("on", "sum"), h=("target", "sum"))
    )
    blocks = blocks[blocks.m > 0]
    observed = int(x.loc[mask, "target"].sum())
    expected = float((blocks.m * blocks.h / blocks.n).sum())
    rng = np.random.default_rng(lead.CFG["seed"])
    draws = np.zeros(lead.CFG["replicates"], dtype=int)
    for b in blocks.itertuples():
        if b.h:
            draws += rng.hypergeometric(
                int(b.h), int(b.n - b.h), int(b.m), size=len(draws)
            )
    return {
        "auc": auc(x[k + "_count"], x.target),
        "expected_hits": rnd(expected),
        "expected_rate": rnd(expected / mask.sum()),
        "p_upper": rnd((1 + (draws >= observed).sum()) / (1 + len(draws))),
    }


def measure(x, ctrl, k, days):
    sel = x[flagged(x, k)]
    active = sel[sel.complete]
    hits = active[active.target.eq(1)]
    broken = hits[(hits.break_lead > 0) & (hits.break_lead <= hits.lead)]
    return {
        "issued": len(sel),
        "unavailable": len(sel) - len(active),
        "per_day": rnd(len(sel) / days),
        "symbols": int(sel.symbol.nunique()),
        "weeks": int(sel.week.nunique()),
        "raw_launch": int(active.lead.gt(0).sum()),
        "lead_q25_median_q75_hours": list(
            map(rnd, hits.lead.quantile([0.25, 0.5, 0.75]))
        ),
        "lead_at_least_3h": int(hits.lead.ge(3).sum()),
        "fixed_ceiling_broken_by_launch": len(broken),
        "fixed_ceiling_median_hours": rnd(broken.break_lead.median()),
        "nonpositive_despite_success": int(hits.net_bp.le(0).sum()),
        "target_ci95": ci(active, active.target, lead.CFG),
        "net_bp_ci95": ci(active, active.net_bp, lead.CFG),
        "all": rates(active),
        "ranking": rank_null(x[x.complete], k),
        **pairs(active, ctrl),
    }


def coverage(l, x, start, stop):
    common = l[l.common]
    out = {
        "all_launches": len(l),
        "common": len(common),
        "symbols": int(common.symbol.nunique()),
    }
    for name in [
        "stage_ready",
        "stage_local",
        "stage_quiet",
        "stage_early",
        "prior_raw",
        "prior_setup",
    ]:
        out[name] = int(common[name].sum())
    for name in ["candidate", *SCORES]:
        leads = common[name + "_lead"]
        usable = common[name + "_usable"]
        sub = x if name == "candidate" else x[flagged(x, name)]
        hits = sub[sub.target.eq(1)]
        times = hits.decision_ms + hits.lead * H
        ii = times.between(start + 24 * H, stop - 25 * H, inclusive="left")
        seen = set(zip(hits.symbol[ii], times[ii]))
        census = set(
            zip(common.loc[usable, "symbol"], common.loc[usable, "decision_ms"])
        )
        missed = census - seen
        if (
            seen - census
            or len(seen) != ii.sum()
            or len(missed) > int((~sub.complete).sum())
        ):
            raise ValueError("Alert and census clocks disagree")
        out[name] = {
            "prior": int(leads.gt(0).sum()),
            "usable": int(usable.sum()),
            "recall": rnd(usable.mean()),
            "at_least_3h": int((usable & leads.ge(3)).sum()),
            "median_lead_h": rnd(leads[usable].median()),
            "right_censored": len(missed),
        }
    return out


def old_overlap(e):
    """Retrospective intersection with frozen first M3-A clocks, never a feature."""
    a = pd.read_parquet(parent.OUT / "events.parquet")
    p = pd.read_parquet(parent.OUT / "paths.parquet")
    s = a.join(p[p.draw.eq(0)].set_index("event_id")[["hit"]])
    s = s[(s.reason == "eligible") & (s.n < 5) & (s.segment == "recent")].copy()
    prior = e[(e.segment == "recent") & ~e.control]
    pairs0 = s.reset_index().merge(prior, on="symbol", suffixes=("_m3", ""))
    delta = (pairs0.decision_ms_m3 - pairs0.decision_ms) / H
    y = pairs0[delta.between(1, 24)].copy()
    if y.event_id.duplicated().any():
        raise ValueError("More than one pre-warning per M3 clock")
    out = {
        "sparse": len(s),
        "original_hits": int(s.hit.sum()),
        "prior_setup": len(y),
        "prior_setup_on_hits": int(y.hit_m3.sum()),
    }
    for k in SCORES:
        z = y[flagged(y, k)]
        out[k] = {"overlap": len(z), "prior_on_hits": int(z.hit_m3.sum())}
    return out


def case_rows():
    tape = pd.read_parquet(OUT / "case_clocks.parquet")
    rows = []

    def stamp(t):
        return (
            pd.to_datetime(int(t), utc=True, unit="ms")
            .tz_convert("Asia/Shanghai")
            .isoformat()
            if pd.notna(t)
            else ""
        )

    for coin in parent.CASE:
        g = tape[tape.symbol.eq(coin + "-USDT-SWAP")]
        if g.empty:
            raise ValueError(f"Missing case {coin}")
        t = g.loc[
            g.launch & g.decision_ms.ge(parent.SPLITS["quote"][0][2]), "decision_ms"
        ].min()
        before = g[g.decision_ms.between(t - 24 * H, t - H)]
        qualified = before[before.setup]
        r = {
            "coin": coin,
            "first_launch_bjt": stamp(t),
            "preceding_6h_breaks": int(before.short.sum()),
            "quiet_breaks": int((before.short & before.breadth.le(0.10)).sum()),
            "quiet_and_early": int(
                (
                    before.short & before.breadth.le(0.10) & before.day.lt(0.05 - 1e-12)
                ).sum()
            ),
            "setup_bjt": "",
            "lead_hours": None,
            "alert_day": None,
            "participation": None,
            "gain_to_launch": None,
            **{k: False for k in SCORES},
        }
        if len(qualified):
            u = qualified.iloc[0]
            r.update(
                setup_bjt=stamp(u.decision_ms),
                lead_hours=int((t - u.decision_ms) / H),
                alert_day=rnd(u.day),
                participation=rnd(u.breadth),
                gain_to_launch=rnd(
                    g.loc[g.decision_ms == t, "price"].iloc[0] / u.price - 1
                ),
            )
            for k in SCORES:
                r[k] = bool(u[k + "_count"] >= 152)
        rows.append(r)
    return pd.DataFrame(rows)


def main():
    e, et = join(OUT)
    b, bt = join(broad.OUT)
    launch = pd.read_parquet(OUT / "launches.parquet")
    coverage_b = pd.read_csv(broad.OUT / "coverage.csv")
    a = {"native": et, "prior_m3_recent": old_overlap(e)}
    g = {"native": bt}
    for splits in parent.SPLITS.values():
        for seg, begin, end in splits:
            sy = e[e.segment.eq(seg)]
            x, ctrl = sy[~sy.control], sy[sy.control]
            l = launch[launch.segment.eq(seg)]
            days = (end - 25 * H - begin) / (24 * H)
            a[seg] = {
                "setups": len(x),
                "unavailable": len(x[~x.complete]),
                "days": rnd(days),
                "full_setup_target": rnd(x.target.mean()),
                "full_setup_hit": rnd(x.hit.mean()),
                "coverage": coverage(l, x, begin, end),
                **{k: measure(x, ctrl, k, days) for k in SCORES},
            }
            by = b[b.segment.eq(seg)]
            counts = coverage_b[coverage_b.segment.eq(seg)]
            arm = pairs(by[~by.control], by[by.control], True)
            arm["eligible_quiet"] = int(counts.quiet.sum())
            arm["eligible_broad"] = int(counts.broad.sum())
            arm["unmatched"] = arm["eligible_quiet"] - arm["paired"]["n"]
            g[seg] = arm
    case_rows().to_csv(OUT / "case.csv", index=False)
    for doc, path in [(a, OUT), (g, broad.OUT)]:
        files = ["events.parquet", "fills.parquet", "config.json", "coverage.csv"]
        if path == OUT:
            files += ["launches.parquet", "case_clocks.parquet", "case.csv"]
        doc["digests"] = {name: sha(path / name) for name in files}
        doc["parent_summary_sha256"] = sha(
            (parent.OUT if path == OUT else OUT) / "summary.json"
        )
        doc["environment"] = {
            "python": sys.version.split()[0],
            "pandas": pd.__version__,
            "numpy": np.__version__,
            "native": "NautilusTrader 1.231.0",
        }
        module = "independent_lead" if path == OUT else "independent_breadth"
        doc["commands"] = [
            f".venv/bin/python -m yoyo.research_workspace.{module} build",
            f"OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 ~/.local/bin/nautilus-python -m yoyo.research_workspace.{module} fill",
            ".venv/bin/python -m yoyo.research_workspace.independent_lead_stats",
        ]
        parent.dump(path / "summary.json", doc)


if __name__ == "__main__":
    main()
