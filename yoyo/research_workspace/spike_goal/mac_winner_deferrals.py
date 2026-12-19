"""Necessary counts of deliberately unfilled winning batches in the Mac pool.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_winner_deferrals <directory>
Mathematical relaxation on immutable Nautilus receipts after revealing all
future net signs. No hindsight flags, selections or order IDs are exported.
"""
from collections import defaultdict
from itertools import combinations
from pathlib import Path
import sys

import numpy as np

from . import mac_sign_routing as prior

chain,c,o,p = prior.chain,prior.c,prior.o,prior.p
SOURCE = p.ROOT/"exp-spike-mac-sign-routing-okx26-20261219-v1"/"okx26-mac-sign-routing.json.gz"
SHA = "a91a4594de79603f7f61c20eeac5567440234db8cf1b75f9afefc1d50a584444"
TARGET = 100000.


def defer(v):
    """Charge exactly one clock, irrespective of the number of alternatives."""
    return np.concatenate(([0.],v[:-1]))


def bounds(rows,marks,width):
    """Upper bank and live basis for each budget 0..width, independently.

    Zero denotes an unreachable state. Since every terminal credit and every
    relaxed interim credit is nonnegative, componentwise maxima dominate
    every feasible continuation. Full slots cannot take or defer a compatible
    offer until a release, so project a pair directly to its first release.
    From a given state, grant each open leg its own remaining peak for free,
    never carrying that transient credit into future settled wealth.
    """
    assert c.SLOTS==2 and width>=0 and len(rows)==len(marks)
    starts,ends,due = defaultdict(list),defaultdict(list),defaultdict(dict)
    for j,(t,v) in enumerate(zip(rows,marks)):
        assert 0<=t["i"]<t["last"] and len(v)==t["last"]-t["i"]+1
        assert np.isfinite(v).all() and v[0]<=0 and v[-1]>0
        starts[t["i"]].append(j)
        ends[t["last"]].append(j)
    final = [float(v[-1])+1.e-12 for v in marks]
    high = [np.maximum.accumulate(v[::-1])[::-1]+1.e-12 for v in marks]
    cash = np.full(width+1,float(c.CAPITAL))
    peak = cash.copy()
    one = {}

    def merge(table,h,bank,basis):
        if h not in table:
            table[h] = bank,basis
        else:
            left,right = table[h]
            table[h] = np.maximum(left,bank),np.maximum(right,basis)

    def pair(at,h,j,bank,left,right):
        a,b = rows[h]["last"],rows[j]["last"]
        dest = due[min(a,b)]
        np.maximum(peak,bank+left*high[h][at-rows[h]["i"]]+right*high[j][0],out=peak)
        if a<b:
            merge(dest,j,bank+left*final[h],right)
        elif b<a:
            merge(dest,h,bank+right*final[j],left)
        else:
            merge(dest,None,bank+left*final[h]+right*final[j],0.)

    for at in sorted(starts.keys()|ends.keys()):
        for j in ends[at]:
            bank,basis = one.pop(j)
            cash = np.maximum(cash,bank+basis*final[j])
        for h,(bank,basis) in due.pop(at,{}).items():
            if h is None:
                cash = np.maximum(cash,bank)
            else:
                assert rows[h]["last"]>at
                merge(one,h,bank,basis)
                np.maximum(peak,bank+basis*high[h][at-rows[h]["i"]],out=peak)
        np.maximum(peak,cash,out=peak)
        batch = starts.get(at)
        if not batch:
            continue
        for h,(bank,basis) in one.items():
            candidates = [j for j in batch if rows[j]["symbol"]!=rows[h]["symbol"]]
            if not candidates:
                continue
            age = at-rows[h]["i"]
            right = bank+basis*(max(0.,float(marks[h][age]))+1.e-12)
            for j in candidates:
                pair(at,h,j,bank,basis,right)
            one[h] = defer(bank),defer(basis)
        # Same-time entry costs are nonpositive. Dropping them lets either
        # simultaneous position use the full pre-batch cash as sizing base.
        for h,j in combinations(batch,2):
            if rows[h]["symbol"]!=rows[j]["symbol"]:
                pair(at,h,j,cash,cash,cash)
        shifted = defer(cash)
        single = shifted if len({rows[j]["symbol"] for j in batch})>1 else cash
        for j in batch:
            one[j] = single,single
            np.maximum(peak,single*(1.+high[j][0]),out=peak)
        cash = shifted
    assert not due and not one
    assert (np.diff(cash)>=-1.e-8).all() and (np.diff(peak)>=-1.e-8).all()
    assert (peak>=cash).all() and np.isfinite(peak).all()
    return cash,peak


def certificate(curve):
    optimistic = curve*(1.+1.e-10)
    possible = np.flatnonzero(optimistic>=TARGET)
    need = int(possible[0]) if len(possible) else None
    return dict(minimum=need,previous=None if need==0 else float(optimistic[-1 if need is None else need-1]),
                upper=optimistic[:None if need is None else need+1].tolist())


def measure(items,market,grid,ref):
    rows = prior.future.positive(items)
    assert len(rows)==ref["perfect_sign"]["candidates"]
    marks = [prior.order.hull.signed(t,market,grid) for t in rows]
    n = len({t["i"] for t in rows})
    assert n==ref["forced_best_order"]["clocks"] and n>0
    # Evaluate more terms of the same count envelope only if needed.
    width = min(n,128)
    while True:
        cash,peak = bounds(rows,marks,width)
        if width==n or cash[-1]>=TARGET:
            break
        width = min(n,width*2)
    exact = ref["forced_best_order"]
    assert not exact["relaxations"]
    assert cash[0]+1.e-5>=exact["end"] and peak[0]+1.e-5>=exact["peak"]
    return dict(positive=len(rows),clocks=n,original=len(items),zero=exact,
                terminal=certificate(cash),marked=certificate(peak))


def evaluate(name,book,market,grid,record):
    groups = dict(chain.cc.groups(book["tickets"]))
    prior.early.paired(groups)
    results = {k:measure(rows,market,grid,record[k]) for k,rows in groups.items()}
    print(name,[(k,v["terminal"]["minimum"],v["marked"]["minimum"]) for k,v in results.items()],flush=True)
    return results


def main(root):
    out = root/"okx26-mac-winner-deferrals.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(SOURCE,SHA)
    engine,book,market,grid,_,_ = prior.early.load()
    result,start,_ = prior.order.m.restore(prior.order.pool.LEDGER)
    assert all(engine[k]==old[k]==result[k] for k in ("versions","risk","costs"))
    assert {k:tuple(v) for k,v in old["windows"].items()}==prior.extra.source.WINDOWS
    for path in map(Path,[prior.__file__,prior.order.__file__,prior.order.hull.__file__,
                          prior.future.__file__,c.__file__,chain.cc.__file__]):
        assert old["sources"][path.name]==o.sha(path)
    result.update(windows=prior.extra.source.WINDOWS,inputs=[*old["inputs"],SHA],
                  sources=dict(old["sources"]),hindsight_only=True,target=TARGET,
                  training_eligible=False,production_eligible=False)
    result["sources"][Path(__file__).name] = o.sha(Path(__file__))
    name = prior.early.rec.NAME
    result["periods"][name] = evaluate(name,book,market,grid,old["periods"][name])
    for name in chain.WINDOWS:
        book,_,market,grid = start(name)
        result["periods"][name] = evaluate(name,book,market,grid,old["periods"][name])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
