"""Summarize predeclared M3-A ranks, hourly null and same-coin matched paths.

One observation per originating signal; controls are averaged before pairing.
Intervals resample full NY signal weeks. They do not remove survivorship or
dependence between calendar weeks. Directional labels do not simulate fills.
"""

from __future__ import annotations

import hashlib
import json
import sys

import numpy as np
import pandas as pd

from yoyo.research_workspace.m3_turnover import CASE, CFG, KEYS, OUT, H, dump

MEASURES = ["hit", "adverse", "both", "high_move", "low_move"]
COST = ["gross_bp", "fee_bp", "net_bp", "slip10_bp", "win"]


def join_data(fills):
    events = pd.read_parquet(OUT / "events.parquet")
    p = pd.read_parquet(OUT / "paths.parquet")
    if (
        p.duplicated(["event_id", "draw"]).any()
        or events.duplicated(["week_ms", "symbol"]).any()
    ):
        raise ValueError("Duplicate signal or control")
    if fills:
        tape = pd.read_parquet(OUT / "fills.parquet")
        p = p.merge(
            tape,
            how="left",
            on=["symbol", "source", "decision_ms"],
            validate="many_to_one",
        )
        if not (
            p.entry_ms.eq(p.decision_ms + H) & p.exit_ms.eq(p.entry_ms + 24 * H)
        ).all():
            raise ValueError("Misaligned fills")
        ratio = p.exit_price / p.entry_price
        if not (
            np.allclose(p.gross_bp, (ratio - 1) * 10000, atol=0.001)
            and np.allclose(p.fee_bp, 5 * (1 + ratio), atol=0.001)
            and np.allclose(p.net_bp, p.gross_bp - p.fee_bp, atol=0.001)
        ):
            raise ValueError("Native fee or notional inconsistency")
        p["slip10_bp"] = p.net_bp - 10 * (1 + ratio)
        p["win"] = p.net_bp.gt(0).astype(float)
    keys = MEASURES + (COST if fills else [])
    obs = p[p.draw == 0].set_index("event_id")
    if not events.loc[obs.index, "decision_ms"].eq(obs.decision_ms).all():
        raise ValueError("Lost event chronology")
    ctrl = p[p.draw > 0].groupby("event_id")[keys].mean().add_prefix("ctrl_")
    return events.join(obs[keys + ["lead_hours"]]).join(ctrl), keys


def rnd(x):
    return round(float(x), 7) if np.isfinite(x) else None


def interval(weeks, values, weights):
    """Bootstrap ratios of sums, retaining every observation in a sampled week."""
    a = (
        pd.DataFrame({"w": weeks, "x": values, "d": weights})
        .groupby("w")
        .sum()
        .to_numpy()
    )
    if len(a) < 2:
        return None
    ids = np.random.default_rng(CFG["seed"]).integers(
        len(a), size=(CFG["replicates"], len(a))
    )
    s = a[ids].sum(axis=1)
    ratios = s[:, 0] / s[:, 1]
    return list(map(rnd, np.quantile(ratios, [0.025, 0.975])))


def auc(score, y):
    n = int(y.sum())
    if n == 0 or n == len(y):
        return None
    return rnd((score.rank()[y == 1].sum() - n * (n + 1) / 2) / (n * (len(y) - n)))


def summary(x, keys):
    paired = x[x.ctrl_hit.notna()]

    def means(g, prefix=""):
        return {k: rnd(g[prefix + k].mean()) for k in keys}

    result = {
        "n": len(x),
        "hits": int(x.hit.sum()),
        "false_alerts": int((x.hit == 0).sum()),
        "weeks": int(x.week_ms.nunique()),
        "unique_symbols": int(x.symbol.nunique()),
        "hit_hour_median": rnd(x.lead_hours.dropna().median()) if x.hit.sum() else None,
        "all": means(x),
        "paired_n": len(paired),
        "paired": means(paired),
        "matched": means(paired, "ctrl_"),
    }
    for k in ["hit"] + (["net_bp"] if "net_bp" in keys else []):
        result["paired_delta_" + k + "_ci95"] = interval(
            paired.week_ms, paired[k] - paired["ctrl_" + k], np.ones(len(paired))
        )
    if "net_bp" in keys and len(x):
        result["net_bp_p05_median_p95"] = list(
            map(rnd, x.net_bp.quantile([0.05, 0.5, 0.95]))
        )
        result["worst_bp"] = rnd(x.net_bp.min())
        result["net_bp_ci95"] = interval(x.week_ms, x.net_bp, np.ones(len(x)))
    return result


def compare(x, key, keys):
    """Compare a fixed number of top picks with equal-size sampling per hour."""
    top = x[x[key + "_rank"] <= x.k]
    z = summary(top, keys)
    z["auc_all_candidates"] = auc(x[key], x.hit)
    z["recall"] = rnd(top.hit.sum() / x.hit.sum()) if x.hit.sum() else None
    weights = x.k / x.n
    z["uniform"] = {k: rnd(np.average(x[k], weights=weights)) for k in keys}
    z["missed_hits"] = int(x.hit.sum() - top.hit.sum())
    h = x.groupby("decision_ms").agg(
        n=("n", "first"),
        k=("k", "first"),
        hits=("hit", "sum"),
        week=("week_ms", "first"),
    )
    if h.k.sum() != len(top) or h.n.sum() != len(x):
        raise ValueError("Ranks or denominator changed after labeling")
    actual = top.groupby("decision_ms").hit.sum().reindex(h.index)
    delta = actual - h.hits * h.k / h.n
    z["hit_lift"] = rnd(delta.sum() / len(top))
    z["lift_ci95"] = interval(h.week, delta, h.k)
    rng = np.random.default_rng(CFG["seed"])
    draws = np.zeros(CFG["replicates"], dtype=int)
    for r in h.itertuples():
        draws += rng.hypergeometric(
            int(r.hits), int(r.n - r.hits), int(r.k), size=len(draws)
        )
    z["hour_perm_p"] = rnd((1 + np.sum(draws >= z["hits"])) / (1 + len(draws)))
    return z


def summarize(events, keys):
    out = {}
    for seg in ["early", "validation", "archive_all", "recent"]:
        g = (
            events[events.source == "archive"]
            if seg == "archive_all"
            else events[events.segment == seg]
        )
        eligible = g[g.reason == "eligible"]
        crowded = eligible[eligible.n >= 5]
        # A missing future must never promote a lower-ranked candidate.
        missing = crowded.groupby("decision_ms").hit.transform("count") != crowded.n
        x = crowded[~missing]
        # Descriptive checks requested by the launch question. Neither
        # subgroup changes the frozen choices, control clocks or trade tape.
        sparse = eligible[eligible.n.lt(5) & eligible.hit.notna()]
        btc = x.day - x.strength
        per_hour = btc.groupby(x.decision_ms)
        if (per_hour.max() - per_hour.min()).max() > 1e-12:
            raise ValueError("BTC benchmarks disagree within an hour")
        weak = x[btc < -1e-12]
        picked = x[x.surge_rank <= x.k]
        if len(x) + len(sparse) + int(missing.sum()) != len(eligible):
            raise ValueError("Missing sparse-hour outcome")
        out[seg] = {
            "raw": len(g),
            "reasons": g.reason.value_counts().to_dict(),
            "missing_outcome": int(eligible.hit.isna().sum()),
            "rows_in_incomplete_hours": int(missing.sum()),
            "hours": int(x.decision_ms.nunique()),
            "all_eligible": summary(eligible.dropna(subset=["hit"]), keys),
            "rankable": summary(x, keys),
            **{k: compare(x, k, keys) for k in KEYS},
            "posthoc_diagnostics": {
                "sparse_hours": summary(sparse, keys),
                "btc_negative_24h_rankable": summary(weak, keys),
                "btc_negative_24h_strength": compare(weak, "strength", keys)
                if len(weak)
                else None,
                "hits_at_or_before_delayed_entry": int(picked.lead_hours.eq(1).sum()),
                "all_hits_recalled": rnd(picked.hit.sum() / eligible.hit.sum())
                if eligible.hit.sum()
                else None,
                "nonpositive_after_hit": int(
                    (picked.hit.eq(1) & picked.net_bp.le(0)).sum()
                )
                if "net_bp" in keys
                else None,
            },
        }
    return out


def check_case(e):
    s = e[e.segment.eq("case")].copy()
    s["time_bjt"] = pd.to_datetime(s.decision_ms, unit="ms", utc=True).dt.tz_convert(
        "Asia/Shanghai"
    )
    s["coin"] = s.symbol.str.split("-").str[0]
    s["screenshot"] = s.coin.isin(CASE)
    s["picked"] = s.n.ge(5) & s.surge_rank.le(s.k)
    cols = [
        "coin",
        "time_bjt",
        "price",
        "day",
        "surge",
        "reason",
        "n",
        "surge_rank",
        "k",
        "picked",
        "screenshot",
    ]
    return s.sort_values(["decision_ms", "surge_rank"])[cols]


def main():
    e, keys = join_data(True)
    stats = summarize(e, keys)
    coverage = json.loads((OUT / "inputs.json").read_text())
    stats["inputs"] = {}
    for src in ("archive", "quote"):
        rows = [r for r in coverage if r["source"] == src]
        stats["inputs"][src] = {
            "missing": [r["symbol"] for r in rows if not r.get("bars")],
            "gaps": sum(r.get("gaps", 0) for r in rows),
            "bars": sum(r.get("bars", 0) for r in rows),
            "zero_turnover": sum(r.get("zero_turnover", 0) for r in rows),
        }
    case = check_case(e)
    case.to_csv(OUT / "case.csv", index=False)
    stats["digests"] = {
        n: hashlib.sha256((OUT / n).read_bytes()).hexdigest()
        for n in (
            "universe.txt",
            "config.json",
            "events.parquet",
            "paths.parquet",
            "inputs.json",
            "fills.parquet",
            "case.csv",
        )
    }
    stats["python"] = sys.version.split()[0]
    dump(OUT / "summary.json", stats)
    print(case[case.screenshot].to_string(index=False))


if __name__ == "__main__":
    main()
