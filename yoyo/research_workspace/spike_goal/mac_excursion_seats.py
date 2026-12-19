"""Two-seat opportunity bound for both halves through contractual expiry.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_excursion_seats <directory>
Endpoint classes compress the favorable movement inequality. They are not
fills or a proposed exit policy. Only aggregate diagnostics are retained.
"""
from bisect import bisect_right
from math import exp, fsum, log1p
from pathlib import Path
import sys

import numpy as np

from . import after_m1 as chain
from . import capital as c
from . import mac_watch_excursion as prior
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-watch-excursion-okx26-20261219-v1"/"okx26-mac-watch-excursion.json.gz"
SHA = "f852e169f9e6a69ebb425da337e7b9458d6d78e24c83aebb74f38fc7ea4fd9e4"


def opportunities(t,market,ohlc,clocks):
    """Upper return through each relevant admission clock, including its entire bar."""
    s,i,end = t["symbol"],t["i"],t["end_i"]
    prices,rates = market[s]
    high,low = ohlc[s]
    full = prior.envelopes(t,prices,rates,high,low)[-1]
    a,b = t["price"],t["side"]
    unit = min(c.RISK/t["risk"],c.CAP/a)
    region = slice(i+1,end+1)
    moves = np.maximum.accumulate(b*((high if b==1 else low)[region]-a))
    credits = np.maximum(0.,-b*prices[region]*rates[region])
    assert len(moves)==end-i and np.isfinite(credits).all()
    result = []
    # Any release can be rounded up to the first later entry clock without
    # blocking another entry. The excursion bound cannot decrease on rounding.
    for at in clocks[bisect_right(clocks,i):bisect_right(clocks,end-1)]+[end]:
        n = at-i
        credit = fsum(credits[:n])
        move = max(0.,float(moves[n-1]))
        def leg_bound(leg):
            # Include rounded native receipts only once their own bar is available.
            gross = leg["gross"]*t["risk"] if leg["j"]<=at else 0.
            net = leg["net"]*t["risk"] if leg["j"]<=at else 0.
            return max(0.,net,max(gross,move)+credit-(c.TAKER+c.SLIP)*a)
        value = unit*.5*fsum(leg_bound(leg) for leg in t["legs"])
        assert not result or value>=result[-1][1]-1.e-12
        if not result or value>result[-1][1]:
            result.append((at,value))
    prior.cost.check(result[-1][1],full)
    return result


def bound(jobs):
    """Skip or select one duration class per entry, retaining both live symbols."""
    assert c.SLOTS==2
    states = {():0.}
    widest = 1
    for start,symbol,options in sorted(jobs,key=lambda r:r[0]):
        current = {}
        for active,value in states.items():
            live = tuple(r for r in active if r[0]>start)
            current[live] = max(current.get(live,0.),value)
        states = current.copy()
        for live,value in current.items():
            if len(live)>=c.SLOTS or any(s==symbol for _,s in live):
                continue
            for until,room in options:
                assert until>start and room>=0
                key = tuple(sorted((*live,(until,symbol))))
                states[key] = max(states.get(key,0.),value+log1p(room))
        widest = max(widest,len(states))
    return dict(n=len(jobs),width=widest,ceiling=c.CAPITAL*exp(max(states.values())),
                loose=prior.compound([r[-1][-1][1] for r in jobs]))


def group(items,record,old,market,ohlc):
    admitted = {v["event"] for v in record["accepted"]}
    clocks = sorted({t["i"] for t in items})
    jobs = {t["event"]:(t["i"],t["symbol"],opportunities(t,market,ohlc,clocks)) for t in items}
    assert len(jobs)==len(items) and admitted<=jobs.keys()
    actual = bound([j for k,j in jobs.items() if k in admitted])
    wide = bound(list(jobs.values()))
    prior.cost.check(actual["loose"],old["bounds"]["both_to_expiry"])
    assert old["actual_peak"]<=actual["ceiling"]+1.e-5
    assert actual["ceiling"]<=wide["ceiling"]+1.e-5
    assert all(v["ceiling"]<=v["loose"]+1.e-5 for v in (actual,wide))
    return dict(funded=actual,eligible=wide)


def main(root):
    out = root/"okx26-mac-excursion-seats.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(SOURCE,SHA)
    history,policy = prior.history,prior.policy
    paid = p.archive(history.SOURCE,history.SHA)
    watch = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    result,start = policy.weeks.watch.prior.baseline()
    assert old["sources"]["mac_watch_excursion.py"]==o.sha(Path(prior.__file__))
    assert {history.SHA,policy.weeks.SHA}<=set(old["inputs"])
    for doc in (old,paid,watch):
        assert all(doc[k]==result[k] for k in ("risk","costs","versions"))
        assert {k:tuple(v) for k,v in doc["windows"].items()}==chain.WINDOWS
    result["inputs"].extend([SHA,history.SHA,policy.weeks.SHA])
    result.update(hindsight_only=True)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,prior.__file__,history.__file__,
        policy.weeks.__file__,policy.shadow.__file__,prior.cost.__file__,chain.__file__,c.__file__])})
    for name in chain.WINDOWS:
        base,_,broad,market,grid = start(name)
        rec = paid["periods"][name]
        doc = watch["periods"][name]
        book = policy.weeks.recover(base,broad,doc["added"])
        chain.check_book(book,doc["accounts"],market,grid)
        allowed = policy.shadow.labels(book,rec["proof"])
        assert allowed==set(rec["eligible"])
        before = old["periods"][name]
        meta = {s:dict(start=int(grid[np.flatnonzero(np.isfinite(market[s][0]))[0]+288]),ohlc_sha256=h)
                for s,h in before["ohlc"].items()}
        prices = prior.series(name,meta,meta.keys(),market,grid)
        tickets = [t for t in book["tickets"] if t["event"] in allowed]
        groups = {k:group(items,rec["accounts"][k],before["accounts"][k],market,prices)
                  for k,items in chain.cc.groups(tickets)}
        result["periods"][name] = groups
        print(name,groups["all"],flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
