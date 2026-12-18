"""Bound every marked peak of a subset of the frozen Mac 15m Nautilus tickets.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.chart_capacity <directory>

Reuse the occupied-slot proof. Between two consecutive entry clocks no new
position can enter. For each open parent use its largest nonnegative contribution
per unit of admission equity over the gap (including its final contribution
after exit). Sum these optimistic maxima even when their peaks are asynchronous.
At the next admission revert to the actual mark fractions there. Only the latter
can affect subsequent sizing. This bounds each 5m close, and never credits a
transient peak as permanent cash. Matching and exit policies are unchanged.
"""
from collections import defaultdict
from pathlib import Path
import platform
import sys

import numpy as np
import pandas as pd

from . import capital as c
from . import chart_btc_capital as bc
from . import chart_cloud as cf
from . import chart_quarter as chart
from . import confirmation_capital as cc
from . import depth_capital as dc
from . import expanded as e
from . import monday_reclaim_capital as mc
from . import observe as o
from . import occupied as oc
from . import peers as p
from . import recent_capital as uc
from . import reclaim as x
from . import reclaim_capital as rc

BASE = p.ROOT/"exp-spike-chart-btc-okx26-20261219-v1"
BTC = "9e2194869cf2f170724ec51a6a7c6f176355922627929908215cdcdedd81932e"


def fractions(t,market,grid):
    """Single-parent closed marks in order, through the last executed leg."""
    s,i,j = t["symbol"],t["i"],t["last"]
    assert 0<=i<j<len(grid) and j==max(v["j"] for v in t["legs"])
    span = slice(i,j+1)
    book = {s:tuple(v[span] for v in market[s])}
    account = c.allocate([e.align(t,-i)],book,grid[span],sample_at=slice(None))
    quantity = min(c.RISK/t["risk"],c.CAP/t["price"])
    assert abs(account["accepted"][0]["units"]/c.CAPITAL-quantity)<1e-10*quantity
    growth = account["sampled_equity"]/c.CAPITAL-1.
    assert np.isfinite(growth).all() and growth[0]<=0
    assert abs(growth[-1]-quantity*t["risk"]*t["net_r"])<1e-10
    return np.maximum(growth,0.)+1e-12


def compute(group,paths):
    ordered = sorted(group,key=lambda t:(t["i"],-t["score"],t["event"]))
    by_time = defaultdict(list)
    finish = {}
    for i,t in enumerate(ordered):
        by_time[t["i"]].append(i)
        finish[i] = float(paths[t["event"]][-1])
    states = {():(c.CAPITAL,)}
    clocks = sorted(by_time)
    last = max((t["last"] for t in ordered),default=0)
    peak,when,width = c.CAPITAL,None,1
    for a,z in zip(clocks,clocks[1:]+[last+1]):
        states = oc.retire(states,ordered,a,finish)
        active = set(by_time[a]).union(*(k for k in states))
        here,high = {},{}
        for idx in active:
            t = ordered[idx]
            seq = paths[t["event"]][a-t["i"]:z-t["i"]]
            here[idx] = float(seq[0])
            high[idx] = float(seq.max())
        for idx in by_time[a]:
            for held,v in list(states.items()):
                if len(held)>=c.SLOTS or any(ordered[q]["symbol"]==ordered[idx]["symbol"] for q in held):
                    continue
                cap = v[0]+sum(w*here[q] for w,q in zip(v[1:],held))
                oc.join(states,(*held,idx),(*v,cap))
        width = max(width,len(states))
        for held,v in states.items():
            upper = v[0]+sum(w*high[q] for w,q in zip(v[1:],held))
            if upper>peak:
                peak,when = upper,[a,z-1]
    terminal = oc.retire(states,ordered,last,finish)[()][0]
    assert terminal<=peak+1e-6
    return dict(end=terminal,peak=max(terminal,peak),interval=when,states=width,n=len(ordered))


def weeks(group,paths,grid,total):
    """Each real parent expires before the next NY week. Controls may span weeks.

    A profitable terminal week can compound at most by its own final bound.
    All weeks ending flat or down multiply the prior peak by at most one
    at settlement. Allow the last week to hit its peak before settlement.
    """
    blocks = defaultdict(list)
    for t in group:
        blocks[t["end_i"]].append(t)
    prior,weekly = [],[]
    end,peak = c.CAPITAL,c.CAPITAL
    minimum = None
    previous = 0
    for stamp,rows in sorted(blocks.items()):
        assert all(previous<=t["i"]<t["last"]<=stamp for t in rows)
        result = compute(rows,paths)
        weekly.append(dict(expiry=int(grid[stamp]),**result))
        peak = max(peak,end*result["peak"]/c.CAPITAL)
        end *= result["end"]/c.CAPITAL
        # Relax the order of earlier winning weeks, never the size of any gain.
        ceiling = result["peak"]
        for n,factor in enumerate([1.]+sorted(prior,reverse=True)):
            ceiling *= factor
            if ceiling>100000.-1e-5:
                minimum = min(minimum,n) if minimum is not None else n
                break
        prior.append(result["end"]/c.CAPITAL)
        previous = stamp
    assert abs(end-total["end"])<1e-5 and abs(peak-total["peak"])<1e-5
    return dict(weeks=weekly,minimum_profitable_prior_weeks=minimum)


def period(name,old,added,fees,rolling):
    book = mc.joined(old,added["increment"])
    market,grid = (uc.marks(book,rolling) if name=="recent" else
                   dc.market_for(name,book["instruments"],fees))
    before = {v["event"] for v in old["tickets"]}
    result = {}
    for label,items in cc.groups(book["tickets"]):
        paths = {t["event"]:fractions(t,market,grid) for t in items}
        assert len(paths)==len(items)
        original = compute([t for t in items if t["event"] in before],paths)
        assert abs(original["end"]-old["ceilings"][label]["upper"])<1e-5
        assert original["peak"]<=old["peaks"][label]["upper"]+1e-5
        groups = {}
        for arm in (*chart.ARMS,"union"):
            subset = [t for t in items if arm=="union" or t["event"].startswith(arm+"/")]
            limits = compute(subset,paths)
            if arm!="union":
                reference = added["accounts"][arm][label]["after"]
                check = c.allocate(subset,market,grid,sample_at=slice(None))
                highest = float(check.pop("sampled_equity").max())
                assert highest==reference["highest"] and all(check[k]==reference[k] for k in check)
                limits.update(observed=check["end"],observed_peak=highest)
                assert highest<=limits["peak"] and check["end"]<=limits["end"]
            else:
                for sub in [*groups.values(),original]:
                    assert sub["end"]<=limits["end"]+1e-5 and sub["peak"]<=limits["peak"]+1e-5
            if label=="all":
                limits.update(weeks(subset,paths,grid,limits))
            groups[arm] = limits
        result[label] = dict(original=original,groups=groups)
        print(name,label,"pre-BTC",round(original["peak"],2),
              [(k,v["n"],round(v["end"],2),round(v["peak"],2),
                v.get("minimum_profitable_prior_weeks")) for k,v in groups.items()],flush=True)
    return result


def main(root):
    import nautilus_trader
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    out = root/"okx26-chart-capacity.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(cf.BASE/"okx26-chart-monday-capital.json.gz",cf.CAPITAL)
    extra = p.archive(BASE/"okx26-chart-btc-capital.json.gz",BTC)
    feed = p.archive(BASE/"okx26-chart-btc.json.gz",bc.FEED)
    _,_,rolling,_,_,fees = rc.load()
    bc.attach(feed,fees,rolling)
    versions = [platform.python_version(),np.__version__,pd.__version__,nautilus_trader.__version__]
    for ledger in (old,extra):
        assert ledger["engine"]["versions"]==versions
        assert ledger["engine"]["sources"]["nautilus_independent.py"]==o.sha(Path(nt.__file__))
        assert ledger["risk"]==[c.CAPITAL,c.SLOTS,c.RISK,c.CAP] and ledger["costs"]==[c.MAKER,c.TAKER,c.SLIP]
    result = dict(inputs=[cf.CAPITAL,BTC,*extra["engine"]["inputs"]],versions=versions,
                  risk=extra["risk"],costs=extra["costs"],periods={})
    for name in x.WINDOWS:
        result["periods"][name] = period(name,old["periods"][name],extra["periods"][name],fees,rolling)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
