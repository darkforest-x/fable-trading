"""Bound the pooled frozen ledger with coincident admissions restricted to two symbols.

.venv/bin/python -m yoyo.research_workspace.spike_goal.concurrency <directory>
At a quote all new positions pay entry friction, so none increases the funds for the
others. Future positive contributions at any mark are bounded by that quote's pre-entry
equity ceiling times the largest two nonnegative per-dollar changes on distinct symbols.
We permit the identities of those two to change at every future mark and grant two
fresh slots even if earlier trades remain open. Both relaxations increase the ceiling.
"""
import sys
from collections import defaultdict
from itertools import groupby
from pathlib import Path

import numpy as np

from . import capital as c
from . import confirmation as m
from . import confirmation_capital as cc
from . import expanded as e
from . import observe as o
from . import peers as p
from . import radar_protected as rp
from . import resonance as r

TRAPS = p.ROOT / "exp-spike-radar-trap-okx26-20261219-v1/okx26-radar-trap-capital.json.gz"
SHA = "6a9ea41bfdc4fccacbe7986d6ad08135870a026f15edb1aca8782b2d8883f5eb"


def positive(symbols, growth):
    """Pointwise positive comparison on an N by future-clocks matrix."""
    assert len(symbols) == len(growth) and np.isfinite(growth).all()
    best = defaultdict(list)
    values = np.maximum(0., growth) + 1e-12
    for s, v in zip(symbols, values):
        best[s].append(v)
    distinct = np.array([np.max(v, axis=0) for v in best.values()])
    return values.sum(axis=0), np.sort(distinct, axis=0)[-c.SLOTS:].sum(axis=0)


def ceilings(tickets, market, times):
    ordered = sorted(tickets, key=lambda t:(t["i"], -t["score"], t["event"]))
    batches = [(i, list(group)) for i, group in groupby(ordered, key=lambda t:t["i"])]
    stamps = np.array([i for i, _ in batches] + [len(times)-1], dtype=int)
    assert (np.diff(stamps) > 0).all()
    estimates = np.full((2, len(stamps)), c.CAPITAL)
    evidence = []
    for n, (i, group) in enumerate(batches):
        growth, symbols = [], []
        for t in group:
            assert all(leg["j"] > i for leg in t["legs"])
            solo = c.allocate([t], market, times, sample_at=stamps[n:])
            assert solo["trades"] == 1 and solo["sampled_equity"][0] <= c.CAPITAL
            fraction = solo["sampled_equity"][1:] / c.CAPITAL - 1
            units = min(c.RISK/t["risk"], c.CAP/t["price"])
            assert abs(fraction[-1]-units*t["risk"]*t["net_r"]) < 1e-10
            growth.append(fraction)
            symbols.append(t["symbol"])
        relaxed, restricted = positive(symbols, np.array(growth))
        estimates[0, n+1:] += estimates[0,n] * relaxed
        estimates[1, n+1:] += estimates[1,n] * restricted
        evidence.append(dict(t=int(times[i]), count=len(group), symbols=len(set(symbols)),
                             initial=estimates[1,n], all_gain=relaxed[-1], allowed_gain=restricted[-1]))
    assert np.all(estimates[1] <= estimates[0] + 1e-6)
    return dict(count=len(tickets), clocks=len(batches), prior=estimates[0,-1], upper=estimates[1,-1],
                multiplicity=sum(t["count"]-min(c.SLOTS, t["symbols"]) for t in evidence), evidence=evidence)


def period(name, prior, dual, traps, fees):
    start, end = o.PERIODS[name]
    grid = np.arange(start-288*o.FIVE, end+o.FIVE, o.FIVE)
    market = {}
    instruments = {**prior["instruments"], **dual["instruments"], **traps["isolated"]["instruments"]}
    for s, meta in instruments.items():
        left = meta["start"]
        frame, digest = c.bars(s, left, end)
        assert digest == meta["ohlc_sha256"]
        offset = (left-start) // o.FIVE
        rates = e.rates_for(fees[s]["ticks"], grid[offset:])
        market[s] = np.pad(frame.close.values, (offset, 0), constant_values=np.nan), np.pad(rates, (offset, 0))
    tickets = prior["tickets"] + dual["tickets"] + traps["isolated"]["tickets"]
    accounts = [*prior["accounts"].values(), *dual["accounts"].values(),
                *traps["isolated"]["accounts"].values(), *[v["accounts"] for v in traps["combined"].values()]]
    results = {}
    for label, group in cc.groups(tickets):
        result = ceilings(group, market, grid)
        assert abs(result["prior"]-traps["union"][label]) < 1e-4
        assert result["upper"] >= max(a[label]["end"] for a in accounts)
        results[label] = result
        print(name, label, {k:v for k,v in result.items() if k != "evidence"}, flush=True)
    return results


def main(path):
    out = path / "okx26-radar-concurrency.json.gz"
    if out.exists():
        raise FileExistsError(out)
    prior = p.archive(m.BASE / "okx26-radar-capital.json.gz", m.PREVIOUS)
    dual = p.archive(rp.BOTH, rp.SHA)
    traps = p.archive(TRAPS, SHA)
    assert prior["risk"] == dual["risk"] == traps["risk"] == [c.CAPITAL, c.SLOTS, c.RISK, c.CAP]
    fees = {**c.read(p.BASE, "funding")["data"],
            **p.archive(r.LEDGER/"okx26-funding.json.gz", e.FUNDING_HASH)["added"]}
    result = dict(inputs=[m.PREVIOUS, rp.SHA, SHA, c.FILES["funding"], e.FUNDING_HASH], risk=traps["risk"],
                  periods={name:period(name, prior["periods"][name], dual["periods"][name],
                                       traps["periods"][name], fees) for name in ("primary", "preceding")})
    payload = c.pack(result)
    with out.open("xb") as stream:
        stream.write(payload)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
