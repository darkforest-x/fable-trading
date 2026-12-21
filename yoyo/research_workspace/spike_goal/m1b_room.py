"""Attribute existing OKX26 M1-B receipts to midpoint room at confirmation.

Only the signal close and frozen geometry enter the comparison. Outcomes are the
original two-leg Nautilus results, not a new execution or a 24-hour excursion.
Run from the project root with .venv/bin/python -m yoyo.research_workspace.spike_goal.m1b_room OUT
"""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal
import gzip
from hashlib import sha256
import json
from pathlib import Path
import platform
from statistics import fmean, median
import subprocess
import sys

import numpy as np

INPUTS = {
    "exp-spike-radar-range-okx26-20261219-v1/okx26-radar.json.gz":
        "1b935fd72bdaf6d74b3e4c99f1cb22cb64d5aa2a6eb37de92b0764c9e940ebed",
    "exp-spike-playbook-paths-okx26-20261221-v1/okx26-playbook-paths.json.gz":
        "e7c77e7dba0bd8ff380e0c8a6f4ac1078f93babb86d4d5ea9a9be6f339c51d67",
}
SEED = 1221
DRAWS = 5000


def room(signal):
    """At the first confirmed clock, compare distances to the existing midpoint and stop."""
    price, mid, stop = (Decimal(str(signal[k])) for k in ("close", "mid", "stop"))
    if signal["side"] != -1 or not 0 < mid < price < stop:
        raise ValueError("Invalid short geometry")
    return float((price - mid) / (stop - price)), price - mid >= stop - price


def join(radar, archive):
    plans = {}
    for batch in radar["batches"]:
        for s in batch["rows"]:
            if s["model"] != "M1-B" or "levels" not in s:
                continue
            key = batch["period"], s["event"]
            assert key not in plans
            plans[key] = s
    out = []
    for r in archive["rows"]:
        if r["code"] != "M1-B":
            continue
        event, = r["events"]
        s = plans.pop((r["period"], event))
        ratio, covers = room(s)
        assert r["symbol"] == s["symbol"] and r["arm"] == s["arm"]
        assert s["plan_time"] < s["t"] == r["time"] - 300000
        assert s["entry_time"] == r["time"] and s["entry"] == r["price"]
        assert s["levels"] == [s["stop"], s["mid"], s["target"]]
        assert r["side"] == -1 and r["stage"] == "plan"
        np.testing.assert_allclose([r["stop"], *r["targets"]], s["levels"], rtol=1e-9, atol=1e-7)
        x, a, b = r["labels"]
        control = (a["net"] + b["net"]) / 2
        out.append(dict(event=event, week=s["week"], period=r["period"], arm=r["arm"],
                        symbol=r["symbol"], t=s["t"], close=s["close"], stop=s["stop"],
                        mid=s["mid"], ratio=ratio, covers=covers, entry=s["entry"],
                        gross=x["gross"], net=x["net"], controls=[a["net"], b["net"]],
                        control=control, edge=x["net"] - control))
    assert not plans and Counter(r["arm"] for r in out) == {"V3": 139, "V4.2": 43}
    return out


def stats(values):
    pos = [v for v in values if v > 0]
    neg = [-v for v in values if v < 0]
    return dict(n=len(values), net=fmean(values), median=median(values), wins=len(pos),
                win=len(pos)/len(values), payoff=fmean(pos)/fmean(neg) if pos and neg else None,
                pf=sum(pos)/sum(neg) if neg else None)


def describe(rows):
    if not rows:
        return None
    net = [r["net"] for r in rows]
    best = max(rows, key=lambda r: r["net"])
    rest = [r for r in rows if r is not best]
    return dict(model=stats(net), control=stats([v for r in rows for v in r["controls"]]),
                weeks=len({r["week"] for r in rows}), symbols=len({r["symbol"] for r in rows}),
                gross=fmean(r["gross"] for r in rows), edge=fmean(r["edge"] for r in rows),
                best=best["event"], without_best={k: fmean(r[k] for r in rest)
                for k in ("net", "control", "edge")} if rest else None)


def gap(rows, field):
    high = [r[field] for r in rows if r["covers"]]
    low = [r[field] for r in rows if not r["covers"]]
    return fmean(high) - fmean(low) if high and low else None


def uncertainty(rows):
    """Resample whole signal weeks together, keeping both controls attached."""
    weeks = sorted({r["week"] for r in rows})
    block = np.zeros((len(weeks), 2, 3))
    for r in rows:
        block[weeks.index(r["week"]), int(r["covers"])] += [1, r["net"], r["edge"]]
    weights = np.random.default_rng(SEED).multinomial(len(weeks), [1/len(weeks)]*len(weeks), DRAWS)
    totals = np.einsum("dw,wgf->dgf", weights, block)
    valid = totals[(totals[:, :, 0] > 0).all(axis=1)]
    result = dict(valid=len(valid))
    for i, field in enumerate(("net", "edge"), 1):
        means = valid[:, :, i]/valid[:, :, 0]
        d = means[:, 1] - means[:, 0]
        leave = {s: gap([r for r in rows if r["symbol"] != s], field)
                 for s in sorted({r["symbol"] for r in rows})}
        result[field] = dict(gap=gap(rows, field), omitted_symbol=leave,
                             ci95=np.quantile(d, [.025, .975]).tolist() if len(d) else None)
    return result


def compare(rows):
    # Pairwise rank concordance with half credit for equal outcomes.
    ordered = sorted(rows, key=lambda r: r["ratio"])
    pairs = [(a, b) for i, a in enumerate(ordered) for b in ordered[:i] if a["ratio"] > b["ratio"]]
    rank = {k: fmean((a[k] > b[k]) + .5*(a[k] == b[k]) for a,b in pairs)
            for k in ("net", "control", "edge")} if pairs else None
    return dict(all=describe(rows), covers=describe([r for r in rows if r["covers"]]),
                shortfall=describe([r for r in rows if not r["covers"]]),
                concordance=rank, gaps=uncertainty(rows))


def generate():
    docs = []
    for name, digest in INPUTS.items():
        buf = (Path("experiments/active") / name).read_bytes()
        if sha256(buf).hexdigest() != digest:
            raise ValueError(name)
        docs.append(json.loads(gzip.decompress(buf)))
    rows = join(*docs)
    groups = defaultdict(list)
    for r in rows:
        for p in ("year", r["period"]):
            groups[r["arm"]+"/"+p].append(r)
    overlap = Counter((r["symbol"], r["t"]) for r in rows)
    return dict(inputs=INPUTS, windows=docs[0]["windows"], seed=SEED, draws=DRAWS,
                shared_clocks=sum(v > 1 for v in overlap.values()), rows=rows,
                groups={key: compare(v) for key, v in groups.items()})


if __name__ == "__main__":
    result = generate()
    result.update(created=datetime.now(timezone.utc).isoformat(),
                  commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                  script=sha256(Path(__file__).read_bytes()).hexdigest(),
                  versions=[platform.python_version(), np.__version__])
    with Path(sys.argv[1]).open("xb") as fp:
        fp.write(gzip.compress(json.dumps(result, sort_keys=True, allow_nan=False).encode(), mtime=0))
