"""Offline bounds on daily watch quotes that retain original protection.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_protected_watch <directory>
No fill is synthesized. Each existing trade may earn its most favorable
excursion through the entire first stop bar, including favorable funding.
Carry the nonnegative allowance immediately and skip freely in the seat bound.
"""
from math import isclose
from pathlib import Path
import sys

import numpy as np

from . import after_m1 as chain
from . import capital as c
from . import mac_excursion_seats as seats
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-excursion-seats-okx26-20261219-v1"/"okx26-mac-excursion-seats.json.gz"
SHA = "0b421b3e28aaccaf1f95a0a2653554021d322d92b20719a0caa309890618c6d9"
history,policy = seats.prior.history,seats.prior.policy


def horizon(t,ohlc):
    """First protective touch after entry, inclusive, up to the contractual deadline."""
    i,end,side,stop = t["i"],t["end_i"],t["side"],t["stop"]
    assert side in (-1,1) and isclose(side*(t["price"]-stop),t["risk"],rel_tol=1e-8)
    assert t["risk"]>0
    high,low = ohlc[t["symbol"]]
    adverse = (low if side==1 else high)[i+1:end+1]
    assert len(adverse)==end-i>0 and np.isfinite(adverse).all()
    hit = np.flatnonzero(side*(adverse-stop)<=0)
    through = i+1+int(hit[0]) if len(hit) else end
    if t["last"]>through:
        raise ValueError(f'Native exit after first touch: {t["event"]}, {t["last"]}, {through}')
    return through


def audit(items,allowed,ref,old,market,ohlc):
    """Recompute the unrestricted archived ceilings before tightening their horizons."""
    eligible = [t for t in items if t["event"] in allowed]
    assert seats.group(eligible,ref,old["prices"],market,ohlc)==old["bounds"]
    live = {r["event"] for r in ref["accepted"]}
    clocks = sorted({t["i"] for t in items})
    jobs = {}
    for t in items:
        end = horizon(t,ohlc)
        original = seats.opportunities(t,market,ohlc,clocks)
        short = end<t["end_i"]
        opts = seats.opportunities(dict(t,end_i=end),market,ohlc,clocks) if short else original
        assert opts[-1][1]<=original[-1][1]+1e-10
        jobs[t["event"]] = ((t["i"],t["symbol"],opts),short,opts[-1][1]+1e-10<original[-1][1])
    assert len(jobs)==len(items) and live<=allowed and live<=jobs.keys()
    results = {}
    for name,keys in (("funded",live),("eligible",allowed),("all_quotes",jobs.keys())):
        rows = [v for k,v in jobs.items() if k in keys]
        value = seats.bound([r[0] for r in rows])
        if name in old["bounds"]:
            earlier = old["bounds"][name]
            assert earlier["n"]==value["n"] and value["ceiling"]<=earlier["ceiling"]+1e-5
            value["unprotected"] = earlier["ceiling"]
        results[name] = dict(value,truncated=sum(r[1] for r in rows),reduced=sum(r[2] for r in rows))
    assert ref["highest"]<=results["funded"]["ceiling"]+1e-5
    assert results["funded"]["ceiling"]<=results["eligible"]["ceiling"]+1e-5
    assert results["eligible"]["ceiling"]<=results["all_quotes"]["ceiling"]+1e-5
    return results


def main(root):
    out = root/"okx26-mac-protected-watch.json.gz"
    if out.exists():
        raise FileExistsError(out)
    raw = p.archive(seats.SOURCE,seats.SHA)
    previous = p.archive(SOURCE,SHA)
    paid = p.archive(history.SOURCE,history.SHA)
    watch = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    result,start = policy.weeks.watch.prior.baseline()
    for doc in (raw,previous,paid,watch):
        assert all(doc[k]==result[k] for k in ("versions","risk","costs"))
        assert {k:tuple(v) for k,v in doc["windows"].items()}==chain.WINDOWS
    assert {seats.SHA,history.SHA,policy.weeks.SHA}<=set(previous["inputs"])
    assert all(previous["sources"][f.name]==o.sha(f) for f in map(Path,[seats.__file__,seats.prior.__file__,c.__file__]))
    result["inputs"].extend([SHA,seats.SHA,history.SHA,policy.weeks.SHA])
    result.update(hindsight_only=True,stop_bar_included=True)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,seats.__file__,seats.prior.__file__,
        history.__file__,policy.__file__,policy.weeks.__file__,policy.shadow.__file__,chain.__file__,c.__file__])})
    for name in chain.WINDOWS:
        base,_,broad,market,grid = start(name)
        doc,rec = watch["periods"][name],paid["periods"][name]
        book = policy.weeks.recover(base,broad,doc["added"])
        chain.check_book(book,doc["accounts"],market,grid)
        allowed = policy.shadow.labels(book,rec["proof"])
        assert allowed==set(rec["eligible"])
        before = raw["periods"][name]
        meta = {s:dict(start=int(grid[np.flatnonzero(np.isfinite(market[s][0]))[0]+288]),ohlc_sha256=h)
                for s,h in before["ohlc"].items()}
        prices = seats.prior.series(name,meta,meta.keys(),market,grid)
        groups = dict(chain.cc.groups(book["tickets"]))
        ids = {t["event"] for t in groups["matched"]}
        assert all({t["event"] for t in groups[k]}==ids for k in ("random1","random2"))
        rows = {}
        for k,items in groups.items():
            old = dict(prices=before["accounts"][k],bounds=previous["periods"][name][k])
            rows[k] = audit(items,allowed,rec["accounts"][k],old,market,prices)
            assert doc["accounts"][k]["highest"]<=rows[k]["all_quotes"]["ceiling"]+1e-5
        result["periods"][name] = rows
        print(name,[round(v["ceiling"],2) for v in rows["all"].values()],flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
