"""Ex-post range bound for any subset and exits of a fixed set of first quotes.

Only a feasibility diagnostic, never a strategy or a fill simulation. A position
uses at most 0.75 times its entry equity. Grant it the best favorable excursion
from the next bar through expiry or reuse of its slot, whichever is earlier.
Also grant every favorable funding transfer, no fees or losses. Use two slots
but ignore symbol conflicts, the stop budget and whether the extremes can fill.

Each contribution before a later admission is bounded by its entry equity
times its positive excursion fraction. Induction bounds the account by the
product of (1 + fraction) along the two slot histories. Maximize that bound
over possible slot assignments, without choosing or emitting any live orders.
.venv/bin/python -m yoyo.research_workspace.spike_goal.room <directory>
"""
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from yoyo.monitor.monday_fib import week_window

from . import capital as c
from . import expanded as e
from . import observe as o
from . import peers as p
from . import resonance as r


def two_slots(weights):
    """Edges are positive factors, row zero is an empty slot, last column is expiry.

    dp[i,j] holds the highest product for already closed chains ending in the
    still-unpriced most recent tickets i and j. Processing k appends it to one
    chain and prices only its predecessor. Non-edges (including ties) are zero.
    """
    size = len(weights)
    assert weights.shape == (size,size+1) and np.isfinite(weights).all()
    dp = np.zeros((size,size))
    dp[0,0] = 1
    for k in range(1,size):
        best = np.max(dp[:k,:k] * weights[None,:k,k], axis=1)
        dp[k,:k] = dp[:k,k] = best
    last = weights[:,-1]
    return float(np.max(dp * last[:,None] * last[None,:]))


def room(ohlc, rates, i, j, side):
    """Future high/low labels begin strictly after the quoted 5m close, including expiry."""
    assert side in (-1,1) and 0 <= i < j < len(ohlc)
    after = ohlc[i+1:j+1]
    price = ohlc[i,3]
    extreme = after[:,1 if side>0 else 2]
    delta = np.maximum.accumulate(np.maximum(0., side*(extreme-price)))
    credits = np.cumsum(np.maximum(0., -side*after[:,3]*rates[i+1:j+1]))
    return 1 + c.CAP*(delta+credits)/price + 1.e-12


def evaluate(items):
    assert c.SLOTS == 2
    data = sorted(items,key=lambda t:(t["i"],t["key"]))
    n = len(data)
    weights = np.zeros((n+1,n+2))
    weights[0,:] = 1.
    starts = np.array([t["i"] for t in data],dtype=int)
    for index,t in enumerate(data,1):
        factors = t["factors"]
        later = starts > t["i"]
        steps = np.minimum(starts[later]-t["i"],len(factors))
        weights[index,1:-1][later] = factors[steps-1]
        weights[index,-1] = factors[-1]
    bound = two_slots(weights)
    free = math.prod(float(t["factors"][-1]) for t in data)
    assert 1. <= bound <= free * (1+1e-9)
    return dict(count=n, two_slot=bound, unlimited=free)


def serialize(items):
    return [dict({k:v for k,v in x.items() if k!="factors"}, max_factor=float(x["factors"][-1]))
            for x in items]

LINES = p.ROOT / "exp-spike-m2-support-okx26-20261219-v1/okx26-m2-support.json.gz"
SOURCE = "dc98e33a612e2a3f919527cb5a52d2560bd729c3dd8e72b3f99dad602c7ce1e3"


def period(name, base, trace, fees):
    start, end = o.PERIODS[name]
    rng = np.random.default_rng(20261219)
    originals, added, expired = [], [], []
    notices = [(b["week"],v) for b in trace["batches"] if b["period"] == name
               for v in b["events"] if v["state"] == "review"]
    for sym, meta in base["instruments"].items():
        extra = [(w,v) for w,v in notices if v["raw"]["x"]+"-USDT-SWAP" == sym]
        if not meta["legs"]:
            assert not extra
            continue
        left = meta["start"]
        frame, digest = c.bars(sym,left,end)
        assert digest == meta["ohlc_sha256"]
        data = frame.to_numpy()
        times = np.arange(left-288*o.FIVE,end+o.FIVE,o.FIVE)
        rates = e.rates_for(fees[sym]["ticks"],times)
        offset = (left-start)//o.FIVE

        def item(key, side, i, j, draw, matches):
            factors = room(data,rates,i,j,side)
            return dict(key=key,side=side,i=i+offset,end=j+offset,draw=draw,matches=matches,
                        t=int(times[i]),symbol=sym,price=float(data[i,3]),factors=factors)

        for t in base["tickets"]:
            if t["symbol"] != sym:
                continue
            x = item(t["event"],t["side"],t["i"]-offset,t["end_i"]-offset,t["draw"],t["matches"])
            assert x["price"] == t["price"] and x["t"] == t["time"]
            originals.append(x)
        keys = c.clock(times,frame.close.to_numpy())
        for week,v in extra:
            raw, review = v["raw"], v["history"][-1]
            key = week+"/"+raw["key"]
            window = week_window(review["t"])
            assert window["week"] == week
            when, until = review["t"]+o.FIVE, min(end,window["expires"])
            if when >= until:
                expired.append(key)
                continue
            i,j = map(int,times.searchsorted([when,until]))
            assert times[i]==when and times[j]==until and data[i-1,3] == review["close"]
            assert i >= 289 and keys[i,2] >= 0
            null = c.random_clocks(i,j-i,keys,rng)
            for draw,z in enumerate([i]+null):
                side = 1 if raw["model"]=="M2-B" else -1
                assert np.array_equal(keys[z],keys[i]) and (draw==0 or abs(z-i)>j-i)
                added.append(item(key,side,z,z+j-i,draw,len(null)))

    assert sum(x["draw"]==0 for x in originals)==base["distinct"]
    assert sum(x["draw"]==0 for x in added) + len(expired)==len(notices)
    groups = {}
    for label, draw in (("all",0),("matched",0),("random1",1),("random2",2)):
        def subset(group):
            return [x for x in group if x["draw"]==draw and (label=="all" or x["matches"]==2)]
        old, new = subset(originals), subset(added)
        assert len({x["key"] for x in old+new}) == len(old+new)
        baseline, combined = evaluate(old), evaluate(old+new)
        assert combined["two_slot"] >= baseline["two_slot"]
        assert c.CAPITAL*baseline["two_slot"] >= base["accounts"][label]["end"]
        groups[label] = dict(baseline=baseline,combined=combined)
    return dict(groups=groups, expired=expired, additions=serialize(added), original=serialize(originals),
                counts=dict(Counter(v["raw"]["model"] for w,v in notices)))


def main(path):
    out = path/"okx26-room.json.gz"
    if out.exists():
        raise FileExistsError(out)
    base = p.archive(r.LEDGER/"okx26-capital.json.gz",r.INPUTS["ledger"])
    trace = p.archive(LINES,SOURCE)
    fees = {**c.read(p.BASE,"funding")["data"],
            **p.archive(r.LEDGER/"okx26-funding.json.gz",e.FUNDING_HASH)["added"]}
    result = dict(created=datetime.now(timezone.utc).isoformat(),inputs=base["inputs"],lines=SOURCE,
                  capital=r.INPUTS["ledger"],units="gross upper factors, not profits",periods={})
    for name in o.PERIODS:
        value = period(name,base["periods"][name],trace,fees)
        print(name,value["groups"],flush=True)
        result["periods"][name] = value
    payload = c.pack(result)
    with out.open("xb") as stream:
        stream.write(payload)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
