"""Preserve still-valid repeated desk reviews until the event is actually funded.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.desk_retry <directory>
Keep the older desk calendar and native risk. Shift an entire sequence for a
matched control, requiring the original clock, volatility and horizon at every
review. Never use a later review to make the real account's earlier decision.
"""
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import gzip
import hashlib
import json
import platform
import sys

import numpy as np
import pandas as pd

from . import capital as c
from . import confirmation_capital as cc
from . import depth_capital as dc
from . import expanded as e
from . import observe as o
from . import peers as p
from . import radar_capital as cap
from . import resonance as r


class Choices:
    """Record or consume admissible paired times selected by the original clock."""
    def __init__(self,requests=None):
        self.requests = requests
        self.allowed = []

    def choice(self,good,size,replace):
        assert not replace
        if self.requests is None:
            self.allowed.append(set(map(int,good)))
            return np.array([],dtype=int)
        asked = self.requests.pop(0)
        assert len(asked)<=size and set(asked)<=set(good)
        return np.array(asked,dtype=int)


def family_rows(rows):
    families = defaultdict(list)
    for row in sorted(rows,key=lambda a:(a["t"],-a["score"],a["event"])):
        if "levels" not in row:
            continue
        group = families[row["event"]]
        assert not group or row["t"]>group[-1]["t"]
        assert row["entry_time"]==row["t"]+o.FIVE<row["expires"]
        assert all((a["symbol"],a["expires"])==(row["symbol"],row["expires"]) for a in group)
        key = row["event"] if not group else row["event"]+"/retry/"+str(len(group))
        group.append(dict(row,event=key))
    return families


def plan(symbol,rows,frame,times,old,rng,digits,offset):
    keys = c.clock(times,frame.close.values)
    families = family_rows(rows)
    expanded,requests,shifts = [],[],{}
    for event,group in families.items():
        tracker = Choices()
        starts = []
        for a in group:
            i,j = map(int,times.searchsorted([a["entry_time"],a["expires"]]))
            starts.append(i)
            c.random_clocks(i,j-i,keys,tracker)
        allowed = set.intersection(*[{q-i for q in options} for options,i in zip(tracker.allowed,starts)])
        prior = old[event]
        assert prior[0]["i"]==starts[0]+offset and prior[0]["symbol"]==symbol
        keep = [prior[d]["i"]-prior[0]["i"] for d in (1,2) if d in prior]
        if len(allowed)<2:
            moves = []
        elif len(keep)==2 and set(keep)<=allowed:
            moves = keep
        else:
            moves = list(map(int,rng.choice(sorted(allowed),size=2,replace=False)))
        shifts[event] = dict(offsets=moves,choices=len(allowed),reviews=len(group))
        expanded.extend(group)
        requests.extend([[i+delta for delta in moves] for i in starts])
    picking = Choices(requests)
    parents,legs = c.orders(expanded,frame,times,picking,precision=digits)
    assert not requests
    reused,ambiguous = [],{}
    for key,t in list(parents.items()):
        a = old.get(t["event"],{}).get(t["draw"])
        if a is None or cc.contract(a)!=cc.contract(t,offset):
            assert t["draw"] or "/retry/" in t["event"]
            continue
        assert a["score"]==t["score"] and a["model"]==t["model"]
        reused.append(dict(a,matches=t["matches"]))
        if any(l["ambiguous"] for l in a["legs"]):
            ambiguous[key] = dict(t)
        del parents[key]
    return parents,legs,reused,ambiguous,shifts


def once(items,market,grid):
    """Resolve suppression strictly after accepted timestamps using the standing allocator.

    Each pass fixes at least the earliest remaining disagreement. No new
    executions are simulated. Removing later reviews cannot affect the past.
    """
    lookup = {t["event"]:t for t in items}
    assert len(lookup)==len(items)
    suppressed = set()
    for _ in range(len(items)+1):
        chosen = [t for t in items if t["event"] not in suppressed]
        account = c.allocate(chosen,market,grid,sample_at=slice(None))
        cutoff = {}
        for a in account["accepted"]:
            key = a["event"]
            cutoff.setdefault(key.split("/retry/")[0],lookup[key]["i"])
        blocked = {k for k,t in lookup.items() if t["i"]>cutoff.get(k.split("/retry/")[0],t["i"])}
        if blocked==suppressed:
            assert len(cutoff)==account["trades"]
            account["highest"] = float(account.pop("sampled_equity").max())
            return dict(account,suppressed=sorted(suppressed))
        suppressed = blocked
    raise AssertionError("Non-causal duplicate suppression")


def compare(items,alt,market,grid):
    first = [t for t in items if "/retry/" not in t["event"]]
    before = once(first,market,grid)
    after = once(items,market,grid)
    base = {t["event"] for t in before["accepted"]}
    funded = {t["event"] for t in after["accepted"]}
    extra = [t for t in after["accepted"] if "/retry/" in t["event"]]
    flagged = {t["event"] for t in items if cap.key(t) in alt}
    stress = once(cap.downside(items,alt),market,grid)
    return dict(before=before,after=after,retries=len(extra),direct=sum(a["net"] for a in extra),
                delta=after["end"]-before["end"],added=sorted(funded-base),lost=sorted(base-funded),
                ambiguous=sorted(flagged&funded),stress={k:stress[k] for k in ("end","max_dd","trades")})


def period(name,feed,prior,fees,engine,root):
    start,end = o.PERIODS[name]
    eligible = {s:m for s,m in prior["instruments"].items() if "start" in m}
    market,grid = dc.market_for(name,eligible,fees)
    for label,group in cc.groups(prior["tickets"]):
        assert c.allocate(group,market,grid)==prior["accounts"][label]
    old = defaultdict(dict)
    for t in prior["tickets"]:
        old[t["event"]][t["draw"]] = t
    rows = [a for b in feed["batches"] if b["period"]==name for a in b["rows"] if "levels" in a]
    rng = np.random.default_rng(20261219)
    tickets,alternative,shifts,audits = [],[],{},{}
    caches,futures = [],[]
    with ProcessPoolExecutor(max_workers=2) as pool:
        for symbol in feed["symbols"][1:]:
            selected = [a for a in rows if a["symbol"]==symbol]
            if not selected:
                continue
            info = eligible[symbol]
            left = info["start"]
            offset = (left-start)//o.FIVE
            frame,digest = c.bars(symbol,left,end)
            assert digest==info["ohlc_sha256"]
            times,rates = grid[offset:],market[symbol][1][offset:]
            digits = 10 if symbol=="PEPE-USDT-SWAP" else 7
            parents,legs,same,amb,choices = plan(symbol,selected,frame,times,old,rng,digits,offset)
            tickets.extend(same)
            shifts.update(choices)
            if amb:
                other = cap.alternate(frame,[a for a in legs if a["parent_id"] in amb],symbol,float(f"1e-{digits}"))
                c.reconcile(amb,other,times,frame.close.values,rates)
                alternative.extend(e.align(t,offset) for t in amb.values())
            if parents:
                jobs = [a for a in legs if a["parent_id"] in parents]
                payload = json.dumps([engine,digest,parents,digits,jobs],sort_keys=True).encode()
                cache = root/(".fills-"+hashlib.sha256(payload+rates.tobytes()).hexdigest()+".json.gz")
                caches.append(cache)
                if not cache.exists():
                    futures.append(pool.submit(cap.fills,(symbol,start,end,left,digest,parents,jobs,digits,rates,cache)))
        for job in futures:
            print(name,job.result().name[:16],flush=True)
    reused = len(tickets)
    for path in caches:
        with gzip.open(path) as stream:
            b = json.load(stream)
        tickets.extend(b.pop("tickets"))
        alternative.extend(b.pop("alternative"))
        audits[b["symbol"]] = b
    assert all(t["time"]==grid[t["i"]] for t in tickets+alternative)
    assert len(tickets)==len(set(map(cap.key,tickets)))
    assert sum(not t["draw"] for t in tickets)==len(rows)
    assert set(shifts)==set(old)
    alt = {cap.key(t):t for t in alternative}
    assert len(alt)==len(alternative)
    accounts = {}
    for label,group in cc.groups(tickets):
        if label=="matched":
            matched = {t["event"] for t in group}
        elif label!="all":
            assert matched=={t["event"] for t in group}
        a = accounts[label] = compare(group,alt,market,grid)
        if label=="all":
            assert all(a["before"][k]==v for k,v in prior["accounts"][label].items())
        print(name,label,a["retries"],a["before"]["end"],a["after"]["end"],a["after"]["max_dd"],flush=True)
    return dict(window=[start,end],reviews=len(rows),reused=reused,instruments=audits,shifts=shifts,
                tickets=tickets,alternative=alternative,accounts=accounts),caches


def main(root):
    import nautilus_trader
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    path = root/"okx26-desk-retry.json.gz"
    if path.exists():
        raise FileExistsError(path)
    feed = p.archive(p.REVIEWS,p.INPUTS["reviews"])
    old = p.archive(r.LEDGER/"okx26-capital.json.gz",r.INPUTS["ledger"])
    fees = {**c.read(p.BASE,"funding")["data"],
            **p.archive(r.LEDGER/"okx26-funding.json.gz",e.FUNDING_HASH)["added"]}
    assert old["versions"]==[platform.python_version(),np.__version__,pd.__version__]
    engine = dict(versions=[*old["versions"],nautilus_trader.__version__],
                  sources={f.name:o.sha(f) for f in map(Path,[__file__,nt.__file__,c.__file__,
                           cap.__file__,dc.__file__,cc.__file__,e.__file__])})
    result = dict(engine=engine,inputs={k:v for k,v in r.INPUTS.items() if k!="boxes"},seed=20261219,periods={})
    caches = []
    for name in o.PERIODS:
        result["periods"][name],used = period(name,feed,old["periods"][name],fees,engine,root)
        caches.extend(used)
    with path.open("xb") as stream:
        stream.write(c.pack(result))
    for path in caches:
        path.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]))
