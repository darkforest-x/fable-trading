"""An optimistic upper bound for any subset of the frozen Nautilus parent ledger.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.occupied <directory>

A state is the set of admitted and still active parents, through their last exit.
Its first value bounds 1000 plus the final contributions of fully closed parents.
Each other value bounds the equity at admission of the corresponding open parent.
At any mark, the parent contribution is bounded above by that admission value
times the positive part of the per-dollar standalone contribution at that mark.
Standalone sizing always dominates per-dollar size under the exposure constraint.

Exits transfer these upper values into the first component. Histories sharing
a surviving set can be merged by componentwise maxima. Both skip and compatible
admit branches remain possible. These monotone operations preserve domination
inductively, even if component maxima come from inconsistent histories or prior
negative marks are disregarded. The terminal value is never a trading result.
"""
import platform
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from . import capital as c
from . import confirmation_capital as cc
from . import depth_capital as dc
from . import expanded as e
from . import leaders as l
from . import observe as o
from . import peers as p
from . import recent as u
from . import resonance as r


def join(table, live, values):
    prior = table.get(live)
    assert len(values) == len(live)+1
    table[live] = values if prior is None else tuple(map(max, values, prior))


def retire(states, parents, at, final):
    result = {}
    for live, values in states.items():
        bank = values[0]
        keep, caps = [], []
        for idx, cap in zip(live, values[1:]):
            if parents[idx]["last"] <= at:
                bank += cap * final[idx]
            else:
                keep.append(idx)
                caps.append(cap)
        join(result, tuple(keep), (bank,*caps))
    return result


def available(live, values, marks, j):
    return values[0] + sum(cap*marks[idx][j] for idx,cap in zip(live, values[1:]))


def ceiling(tickets, market, grid):
    parents = sorted(tickets, key=lambda a:(a["i"],-a["score"],a["event"]))
    stamps = np.array(sorted({t["i"] for t in parents} | {len(grid)-1}), dtype=int)
    assert len(set(t["event"] for t in parents)) == len(parents)
    by_start = {}
    marks, final = [], []
    for idx,t in enumerate(parents):
        assert t["i"] < t["last"] <= stamps[-1] and t["last"] == max(s["j"] for s in t["legs"])
        solo = c.allocate([t], market, grid, sample_at=stamps)
        size = min(c.RISK/t["risk"], c.CAP/t["price"])
        assert abs(solo["accepted"][0]["units"] / c.CAPITAL - size) < 1e-10 * size
        contribution = solo["sampled_equity"]/c.CAPITAL-1
        assert np.isfinite(contribution).all()
        assert abs(contribution[-1] - size*t["risk"]*t["net_r"]) < 1e-10
        marks.append(np.maximum(0.,contribution)+1e-12)
        final.append(marks[-1][-1])
        by_start.setdefault(t["i"], []).append(idx)
    states = {(): (c.CAPITAL,)}
    evidence = []
    for j, at in enumerate(stamps):
        states = retire(states, parents, at, final)
        pre = max(available(live, values, marks, j) for live, values in states.items())
        for idx in by_start.get(at, []):
            # A given parent can enter at most once. Keep all existing skip branches.
            for live, values in list(states.items()):
                if len(live) >= c.SLOTS or any(parents[k]["symbol"] == parents[idx]["symbol"] for k in live):
                    continue
                limit = available(live, values, marks, j)
                join(states, (*live,idx), (*values,limit))
        evidence.append(dict(t=int(grid[at]), upper=float(pre), states=len(states)))
    assert set(states) == {()}
    return dict(upper=float(states[()][0]), evidence=evidence, count=len(parents), clocks=len(stamps)-1)


def period(name, prior, leaders, fees):
    market, grid = dc.market_for(name, prior["instruments"], fees)
    limits = {}
    for label, group in cc.groups(prior["tickets"]):
        bound = ceiling(group, market, grid)
        looser = prior["pooled"][label]
        assert all(bound[k] == looser[k] for k in ("count","clocks"))
        actual = {k:v[label]["end"] for k,v in prior["accounts"].items()}
        for arm, variants in leaders["accounts"].items():
            for policy, accounts in variants.items():
                actual[arm+"/"+policy] = accounts[label]["end"]
        assert max(actual.values()) <= bound["upper"] <= looser["upper"]+1e-5
        limits[label] = dict(bound, old=looser["upper"], accounts=actual)
        print(name,label,bound["count"],bound["clocks"],looser["upper"],bound["upper"],
              max(t["states"] for t in bound["evidence"]),flush=True)
    return limits


def main(root):
    import nautilus_trader
    out = root / "okx26-occupied.json.gz"
    if out.exists():
        raise FileExistsError(out)
    ledger = p.archive(l.BASE/"okx26-quarter-capital.json.gz", l.LEDGER)
    leaders = p.archive(u.RANK_SOURCE, u.RANKS)
    versions = [platform.python_version(),np.__version__,pd.__version__,nautilus_trader.__version__]
    assert versions == ledger["engine"]["versions"] == leaders["versions"]
    assert ledger["costs"] == [c.MAKER,c.TAKER,c.SLIP] and ledger["risk"] == [c.CAPITAL,c.SLOTS,c.RISK,c.CAP]
    fees = {**c.read(p.BASE,"funding")["data"],
            **p.archive(r.LEDGER/"okx26-funding.json.gz",e.FUNDING_HASH)["added"]}
    result = dict(inputs=[l.LEDGER,u.RANKS,c.FILES["funding"],e.FUNDING_HASH], windows=o.PERIODS,
                  versions=versions, risk=ledger["risk"], costs=ledger["costs"], periods={})
    for name, prior in ledger["periods"].items():
        result["periods"][name] = period(name, prior, leaders["periods"][name], fees)
    payload = c.pack(result)
    with out.open("xb") as stream:
        stream.write(payload)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
