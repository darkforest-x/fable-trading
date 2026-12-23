"""Joint uncertainty for already settled M1-D books, without re-trading.

The two estimands use different populations: funded net wins and matched
independent net-R differences. Whole original NY signal weeks move together.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import platform
import subprocess
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from . import m1d_rejection_width as width
from . import m1d_relative_btc as rel

ROOT = rel.ROOT.parent / "exp-spike-m1d-common-weeks-okx60-20261223-v1"
PARENTS = (rel.e, rel.v, width, rel.parent, rel)
sha = rel.o.sha


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    assert cfg["parents"] == {
        p.ROOT.name: sha(p.ROOT / "summary.json") for p in PARENTS
    }
    assert cfg["arms"] == list(
        dict.fromkeys(a for p in PARENTS for a in p.config()["arms"])
    )
    for p in PARENTS:
        prior = p.config()
        for key in ("dates_utc_exclusive", "costs", "controls", "gate", "risk"):
            assert cfg[key] == prior[key]
    return cfg


def calendar(cfg):
    a, z = (date.fromisoformat(cfg[k]) for k in ("start_week", "end_week_inclusive"))
    assert a.weekday() == z.weekday() == 0
    return [(a + timedelta(days=i)).isoformat() for i in range(0, (z - a).days + 1, 7)]


def tickets():
    """Read the frozen Nautilus net R and both original matches, with no new valuation."""
    result = {}
    for pair in rel.parent.pairs().values():
        for _, (_, orders), _, _ in pair:
            for t in orders:
                key = (t["event"], t["draw"])
                assert key not in result
                result[key] = t["net_r"]
    return result


def series(cfg):
    weeks = calendar(cfg)
    indices = {week: i for i, week in enumerate(weeks)}
    net = tickets()
    columns = {}
    summaries = {}
    samples = {}
    events = None
    for parent in PARENTS:
        s = json.loads((parent.ROOT / "summary.json").read_text())
        obj = rel.w.feed.archived(parent.ROOT, "okx60-accounts.json.gz")
        events = events or obj["events"]
        assert obj["events"] == events
        for tag, result in s["total"].items():
            parts = [v[tag] for v in obj["record"]["accounts"].values()]
            paid = [a for p in parts for a in p["all"]["accepted"]]
            signals = [a for p in parts for a in p["independent"]]
            matched = [a for a in signals if a["matches"] == 2]
            ids = sorted(a["event"] for a in signals)
            assert len(set(ids)) == len(ids) == result["signals"]
            assert (
                len(paid) == result["all"]["trades"]
                and len(matched) == result["paired_delta_r"]["n"]
            )
            d = np.zeros((len(weeks), 2, 2))
            for a in paid:
                k = a["event"]
                assert (net[k, 0] > 0) == (a["net"] > 0)
                d[indices[events[k]["week"]], 0] += [int(a["net"] > 0), 1]
            for a in matched:
                k = a["event"]
                assert net[k, 0] == a["net_r"]
                delta = net[k, 0] - (net[k, 1] + net[k, 2]) / 2
                d[indices[events[k]["week"]], 1] += [delta, 1]
            for i, measure in enumerate(cfg["estimands"]):
                num, count = d[:, i].sum(axis=0)
                z = result[measure]
                assert int(np.count_nonzero(d[:, i, 1])) == z["weeks"]
                assert count == z["n"] and abs(num / count - z["mean"]) < 1e-12
            if tag in columns:
                assert np.array_equal(columns[tag], d) and samples[tag] == ids
                assert summaries[tag] == result
            columns[tag] = d
            summaries[tag] = result
            samples[tag] = ids
    assert list(columns) == cfg["arms"]
    return weeks, np.stack(list(columns.values()), axis=1), summaries, samples


def resample(n, block, draws, seed):
    """Circular runs of consecutive weeks, one shared index vector per draw."""
    if not 1 <= block <= n:
        raise ValueError(block)
    starts = np.random.default_rng(seed).integers(
        n, size=(draws, (n + block - 1) // block)
    )
    return ((starts[:, :, None] + np.arange(block)) % n).reshape(draws, -1)[:, :n]


def limits(table, indices, level):
    """One-sided max standardized error over both endpoints and every label."""
    n = len(table)
    point = table.sum(axis=0)
    point = point[..., 0] / point[..., 1]
    if indices.shape[1] != n or np.any(indices < 0) or np.any(indices >= n):
        raise ValueError("Invalid index matrix")
    weights = np.stack([np.bincount(row, minlength=n) for row in indices]).astype(float)
    summed = np.einsum("dw,wijk->dijk", weights, table, optimize=False)
    assert np.allclose(summed[:5], table[indices[:5]].sum(axis=1))
    if (summed[..., 1] <= 0).any():
        raise ValueError("Empty resampled denominator")
    estimate = summed[..., 0] / summed[..., 1]
    se = estimate.std(axis=0, ddof=1)
    if not np.isfinite(estimate).all() or np.any(se <= 0):
        raise ValueError("Degenerate resampled statistic")
    errors = (estimate - point) / se
    critical = float(np.quantile(errors.max(axis=(1, 2)), level, method="higher"))
    per_column = np.quantile(errors, level, axis=0, method="higher")
    return critical, point, point - critical * se, point - per_column * se, se


def run():
    cfg = config()
    weeks, table, totals, ids = series(cfg)
    results = {}
    trace = {}
    for block in cfg["blocks"]:
        indices = resample(len(weeks), block, cfg["draws"], cfg["seed"])
        critical, point, lower, single, se = limits(table, indices, cfg["level"])
        measures = {}
        for i, k in enumerate(cfg["arms"]):
            measures[k] = {
                m: {
                    "point": point[i, j],
                    "se": se[i, j],
                    "joint_lower": lower[i, j],
                    "single_lower": single[i, j],
                }
                for j, m in enumerate(cfg["estimands"])
            }
        results[str(block)] = {"critical": critical, "measures": measures}
        trace[str(block)] = hashlib.sha256(indices.astype("<i8").tobytes()).hexdigest()
    s = io.StringIO()
    writer = csv.writer(s)
    writer.writerow(
        [
            "label",
            "same_selection_as",
            "signals",
            "wins",
            "funded",
            "paired_events",
            "gross",
            "net",
            "max_dd",
            "matched",
            "random1",
            "random2",
            "win_rate",
            "paired_delta_r",
            *[f"{n}w_lower_{m}" for n in cfg["blocks"] for m in cfg["estimands"]],
        ]
    )
    seen = {}
    for i, k in enumerate(cfg["arms"]):
        old = seen.setdefault(tuple(ids[k]), k)
        assert totals[old] == totals[k]
        t = totals[k]
        a = t["all"]
        writer.writerow(
            [
                k,
                old,
                t["signals"],
                a["win"],
                a["trades"],
                t["paired_delta_r"]["n"],
                a["components"]["gross"],
                a["net"],
                a["max_dd"],
                *[t[g]["net"] for g in ("matched", "random1", "random2")],
                a["win_rate"],
                t["paired_delta_r"]["mean"],
                *[
                    results[str(n)]["measures"][k][m]["joint_lower"]
                    for n in cfg["blocks"]
                    for m in cfg["estimands"]
                ],
            ]
        )
    dst = ROOT / "okx60-comparison.csv"
    raw = s.getvalue().encode("utf-8-sig")
    if dst.exists():
        assert dst.read_bytes() == raw
    else:
        dst.write_bytes(raw)
    arrays = ROOT / "okx60-weekly.json.gz"
    rel.e.h.save(
        arrays,
        {"weeks": weeks, "labels": cfg["arms"], "sums_and_counts": table.tolist()},
    )
    summary = {
        "code": subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip(),
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "results": results,
        "indices_sha": trace,
        "weeks": len(weeks),
        "empty_weeks": int((table[:, :, :, 1].sum(axis=(1, 2)) == 0).sum()),
        "distinct_signal_sets": len(seen),
        "versions": [platform.python_version(), np.__version__],
        "training_eligible": False,
        "production_eligible": False,
        "sources": {Path(__file__).name: sha(Path(__file__))},
        "files": {p.name: sha(p) for p in (ROOT / "config.json", dst, arrays)},
    }
    target = ROOT / "summary.json"
    if target.exists():
        old = json.loads(target.read_text())
        assert all(
            old[k] == v for k, v in summary.items() if k not in ("code", "created_utc")
        )
    else:
        target.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    run()
