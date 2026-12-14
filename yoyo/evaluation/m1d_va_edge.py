"""Disjoint attribution of the frozen M1-D TPO value-rejection cohort.

No new fills or screens. Existing native orders carry their original matched
timing estimates. One real signal week remains a single resampling unit.
"""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.evaluation.btc_weekly_tpo_magnet import digest
from yoyo.research_workspace.m1_touch_stats import metrics

ROOT = Path("experiments/active")
BASE = ROOT / "exp-m1d-va-edge-okx26-um632-20261215-v1"
CFG = json.loads((BASE / "config.json").read_text())
SOURCE = ROOT / CFG["source"] / "results"
EDGES = ("VAH", "VAL", "both")


def inputs(venue):
    receipt = json.loads((SOURCE / "receipt.json").read_text())
    events = SOURCE / f"events_{venue}.csv.gz"
    report = SOURCE / "summary.json"
    for file in [events, report]:
        if digest(file) != receipt["sha256"][file.name]:
            raise ValueError(file)
    data = pd.read_csv(events, float_precision="round_trip")
    assert data.trade_id.is_unique and not data.review.any()
    assert data.selected.eq(True).equals(data.category.isin(EDGES))
    assert (data.confirm_ms < data.entry_ms).all()
    expected = json.loads(report.read_text())["venues"][venue]
    for period, record in expected.items():
        g = data if period == "FULL" else data[data.split == period]
        z = g[g.category.isin(EDGES)]
        assert len(z) == record["selected"]["n"]
        assert abs(z.net_r.sum() - record["selected"]["sum_r"]) < 1e-9
    return data


def receipt(folder, out, script, extra):
    rev = subprocess.check_output(
        [
            "git",
            "log",
            "-1",
            "--format=%H",
            "--",
            str(script),
            str(folder / "config.json"),
        ],
        text=True,
    ).strip()
    info = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "generator_commit": rev,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "config_sha256": digest(folder / "config.json"),
        "builder_sha256": digest(script),
        "parent_receipt_sha256": digest(SOURCE / "receipt.json"),
        **extra,
        "sha256": {p.name: digest(p) for p in sorted(out.iterdir())},
    }
    dump(out / "receipt.json", info)


def dump(path, data):
    path.write_text(
        json.dumps(data, allow_nan=False, indent=2, default=lambda x: x.item()) + "\n"
    )


def estimate(point, draws, eligible):
    valid = draws[np.isfinite(draws)]
    return {
        "mean": point if np.isfinite(point) else None,
        "valid_draws": len(valid),
        "ci": np.percentile(valid, [2.5, 97.5]).tolist()
        if eligible and len(valid)
        else None,
    }


def contrast(frame):
    """Same week weights for both edges, including weeks dominated by one edge."""
    sample = frame[frame.category.isin(EDGES[:2])]
    weeks = sorted(sample.week.unique())
    if not weeks:
        return {}
    n = len(weeks)
    weights = np.random.default_rng(CFG["seed"]).multinomial(
        n, np.full(n, 1 / n), size=CFG["draws"]
    )
    result = {}
    for var in ["net_r", "excess"]:
        draws = {}
        means = {}
        counts = {}
        cells = {}
        for edge in EDGES[:2]:
            g = sample.loc[sample.category.eq(edge)].dropna(subset=[var])
            agg = (
                g.groupby("week")[var]
                .agg(["sum", "count"])
                .reindex(weeks, fill_value=0)
            )
            total, count = np.einsum(
                "ij,jk->ik", weights, agg.to_numpy(), optimize=False
            ).T
            draws[edge] = np.divide(
                total, count, out=np.full(len(total), np.nan), where=count > 0
            )
            counts[edge] = g.week.nunique()
            means[edge] = g[var].mean()
            cells[edge] = estimate(means[edge], draws[edge], counts[edge] > 1)
        cells["VAL_minus_VAH"] = estimate(
            means["VAL"] - means["VAH"],
            draws["VAL"] - draws["VAH"],
            min(counts.values()) > 1,
        )
        avg = (
            sample.groupby(["week", "category"])[var]
            .mean()
            .unstack()
            .reindex(columns=EDGES[:2])
            .dropna()
        )
        cells["common_weeks"] = {
            "n": len(avg),
            "equal_week_gap": float((avg.VAL - avg.VAH).mean()) if len(avg) else None,
        }
        result[var] = cells
    return result


def detail(g):
    if g.empty:
        return {"n": 0, "sum_r": 0.0}
    result = metrics(g)
    by_week = g.groupby("week").net_r.sum()
    best = by_week.idxmax()
    result.update(
        unique_symbol_weeks=len(g.drop_duplicates(["symbol", "week"])),
        matched_net_total=g[g.control.notna()].net_r.sum(),
        control_total=g.control.sum(),
        excess_total=g.excess.sum(),
        best_week=best,
        without_best_week=g[g.week.ne(best)].net_r.mean(),
        without_best_order=(g.net_r.sum() - g.net_r.max()) / (len(g) - 1)
        if len(g) > 1
        else None,
    )
    return {k: None if pd.isna(v) else v for k, v in result.items()}


def summarize(g):
    known = g[g.category.isin([*EDGES, "none"])]
    chosen = known[known.category.ne("none")]
    groups = {key: detail(known[known.category.eq(key)]) for key in [*EDGES, "none"]}
    assert len(chosen) == sum(groups[k]["n"] for k in EDGES)
    assert abs(chosen.net_r.sum() - sum(groups[k]["sum_r"] for k in EDGES)) < 1e-9
    return {
        "population": len(g),
        "excluded_profiles": len(g) - len(known),
        "all": detail(known),
        "selected": detail(chosen),
        "groups": groups,
        "contrasts": contrast(chosen),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=BASE / "results")
    out = parser.parse_args().output
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(out)
    out.mkdir(exist_ok=True, parents=True)
    venues = {}
    for venue in CFG["end"]:
        data = inputs(venue)
        venues[venue] = {
            p: summarize(data if p == "FULL" else data[data.split.eq(p)])
            for p in ("IS", "OOS", "FULL")
        }
        selected = data[data.category.isin(EDGES)]
        selected.groupby(["split", "week", "category"]).agg(
            orders=("trade_id", "size"),
            matched=("control", "count"),
            gross_total=("gross_r", "sum"),
            net_total=("net_r", "sum"),
            control_total=("control", "sum"),
            excess_total=("excess", "sum"),
        ).to_csv(out / f"weeks_{venue}.csv")
    cis = [
        z["OOS"]["contrasts"][k]["VAL_minus_VAH"]["ci"]
        for z in venues.values()
        for k in ("net_r", "excess")
    ]
    support = all(x and x[0] > 0 for x in cis) or all(x and x[1] < 0 for x in cis)
    dump(
        out / "summary.json",
        {
            "experiment_id": BASE.name,
            "venues": venues,
            "decision": "historical_difference" if support else "inconclusive",
            "training_eligible": False,
            "production_eligible": False,
        },
    )
    receipt(BASE, out, Path(__file__), {})


if __name__ == "__main__":
    main()
