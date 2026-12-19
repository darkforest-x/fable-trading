"""Preserve the original first exit in the unresolved daily watch upper bound.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_protected_first <directory>
This is a removal of impossible exposure from an aggregate inequality.
No runner rule, trading signal, alternative fill or membership is generated.
"""
from pathlib import Path
import sys

import numpy as np

from . import after_m1 as chain
from . import capital as c
from . import mac_protected_watch as source
from . import observe as o
from . import peers as p

seats = source.seats
SOURCE = p.ROOT/"exp-spike-mac-protected-watch-okx26-20261219-v1"/"okx26-mac-protected-watch.json.gz"
SHA = "c98212f31361c59c7d1beaa127759d7cab2bc12447e3de75a8b240912eb9ecca"


def narrow(t,market,prices,clocks):
    """Intersect two upper bounds, never rate a future return as an admission signal.

    Before any release, both legs are bounded by the old prefix allowance.
    Over the whole contract the first leg cannot exceed its native holding
    envelope, even at a floating peak. The second can use the whole stop
    horizon. A leg still open at its original first exit requires its seat.
    """
    s = t["symbol"]
    short = dict(t,end_i=source.horizon(t,prices))
    loose = seats.opportunities(short,market,prices,clocks)
    held,runner,both = seats.prior.envelopes(short,*market[s],*prices[s])
    assert held<=runner<=both
    first = min(leg["j"] for leg in t["legs"])
    offers = {}
    for at,value in loose:
        offers[max(first,at)] = min(value,runner)
    locked = list(offers.items())
    seats.prior.cost.check(locked[-1][1],runner)
    return loose,locked


def compare(items,market,prices,old,ref):
    clocks = sorted({t["i"] for t in items})
    jobs = [[],[]]
    for t in items:
        for batch,options in zip(jobs,narrow(t,market,prices,clocks),strict=True):
            batch.append((t["i"],t["symbol"],options))
    before,after = map(seats.bound,jobs)
    assert all(old[k]==v for k,v in before.items())
    assert ref["highest"]<=after["ceiling"]+1e-5
    assert after["ceiling"]<=before["ceiling"]+1e-5
    return dict(unrestricted=before,first_fixed=after,original_peak=ref["highest"],
                reduced=sum(a[2][-1][1]>b[2][-1][1]+1e-10 for a,b in zip(*jobs,strict=True)))


def main(root):
    out = root/"okx26-mac-protected-first.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(SOURCE,SHA)
    raw = p.archive(seats.SOURCE,seats.SHA)
    policy = source.policy
    watch = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    result,start = policy.weeks.watch.prior.baseline()
    assert all(old["sources"][f.name]==o.sha(f) for f in map(Path,[
        source.__file__,seats.__file__,seats.prior.__file__,policy.weeks.__file__,c.__file__]))
    for doc in (old,raw,watch):
        assert all(doc[k]==result[k] for k in ("versions","risk","costs"))
        assert {k:tuple(v) for k,v in doc["windows"].items()}==chain.WINDOWS
    assert {seats.SHA,policy.weeks.SHA}<=set(old["inputs"])
    pre = {k:r["all"]["all_quotes"]["ceiling"] for k,r in old["periods"].items()}
    assert [k for k,v in pre.items() if v>100000.]==["recent"] and c.CAPITAL==1000.
    result["inputs"].extend([SHA,seats.SHA,policy.weeks.SHA])
    result.update(hindsight_only=True,previous_full_bounds=pre)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,source.__file__,seats.__file__,
        seats.prior.__file__,policy.weeks.__file__,chain.__file__,c.__file__])})
    name = "recent"
    base,_,broad,market,grid = start(name)
    doc = watch["periods"][name]
    book = policy.weeks.recover(base,broad,doc["added"])
    chain.check_book(book,doc["accounts"],market,grid)
    meta = {s:dict(start=int(grid[np.flatnonzero(np.isfinite(market[s][0]))[0]+288]),ohlc_sha256=h)
            for s,h in raw["periods"][name]["ohlc"].items()}
    prices = seats.prior.series(name,meta,meta.keys(),market,grid)
    groups = dict(chain.cc.groups(book["tickets"]))
    ids = {t["event"] for t in groups["matched"]}
    assert all({t["event"] for t in groups[k]}==ids for k in ("random1","random2"))
    rows = {}
    for k,items in groups.items():
        previous = old["periods"][name][k]["all_quotes"]
        rows[k] = compare(items,market,prices,previous,doc["accounts"][k])
        print(k,rows[k],flush=True)
    result["periods"][name] = rows
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
