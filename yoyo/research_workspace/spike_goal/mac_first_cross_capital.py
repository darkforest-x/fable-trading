"""Test M15 raw crossing as non-trading context on frozen Mac M2-A receipts.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_first_cross_capital <directory> <sha>
A second crossing after NY Monday's packet boundary does not reset an earlier
one. Only strictly later weekly confirmations may be funded.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import early_mac_capital as mac
from . import mac_first_cross as probe
from . import mac_half_msb_capital as earlier
from . import mac_union as union
from . import observe as o
from . import peers as p


def watches(name,batches,index,grid):
    """First strict wick crossing per known box per NY week, observed at the M15 close."""
    start,end = chain.WINDOWS[name]
    found = {}
    for b in sorted(batches,key=lambda b:b["cutoff"]):
        if b["period"]!=name:
            continue
        expiry = min(b["expires"],end)
        for row in index[b["feed_sha"]]["rows"]:
            assert b["start"]<row["t"]<=b["cutoff"] and row["event"].endswith("/"+b["week"])
            if not start<=row["t"]<end or row["event"] in found:
                continue
            j = int(grid.searchsorted(expiry))
            assert grid[j]==expiry and row["ready"]<=row["t"]-o.QUARTER
            found[row["event"]] = dict(row,week=b["week"],end_i=j,time=row["t"],
                                       score=0,draw=0,targets=[None,row["upper"]])
    assert len(found)==len({(w["symbol"],w["time"]) for w in found.values()})
    return found


def evaluate(name,inputs,batches,index,prior):
    raw,_,left,_,market,grid,weekly,_,observed = inputs[:9]
    old,aliases = mac.old.cohort(observed,weekly)
    assert old==prior["parents"] and sorted(r["event"] for r in observed["tickets"])==prior["observed"]
    book,copies = chain.extend(raw,weekly,old)
    assert copies==prior["copies"]
    chain.check_book(book,prior["accounts"],market,grid)
    watch = watches(name,batches,index,grid)
    parents,duplicates = earlier.links(watch,weekly)
    assert duplicates==aliases
    info = mac.fast.references(name,[batches],dict.fromkeys(parents,0),
                dict(tickets=list(watch.values())),weekly,parents,clocks=("15m",))
    for k,r in info.items():
        w = watch[parents[k]]
        assert r["earlier"]==w["t"]<r["decision"] and r["decision"]%o.QUARTER==0
        assert r["box"]["ready"]<=r["decision"] and w["week"]==k.split("/")[2]
    record = chain.evaluate(name,raw,weekly,left,market,grid,parents)
    stats = mac.fast.details(record,mac.pc.subset(weekly,set(parents)),info,market,grid)
    record.update(reference=info,observed=watch,aliases=duplicates,details=stats,prior_observed=len(observed["tickets"]),
                  added=sorted(parents.keys()-old.keys()),removed=sorted(old.keys()-parents.keys()))
    for label,v in record["accounts"].items():
        prev = prior["accounts"][label]
        v.update(m1_end=prev["end"],m1_delta=v["end"]-prev["end"])
    print(name,len(watch),len(parents),len(record["added"]),len(record["removed"]),
          stats["all"]["funded"]["n"],stats["all"]["signals"]["paid_final"],flush=True)
    return record


def main(root,digest):
    out = root/"okx26-mac-first-cross-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,_ = mac.load(union.ROOT,union.SHA)
    data = p.archive(root/"okx26-mac-first-cross.json.gz",digest)
    past = p.archive(union.ROOT/"okx26-early-mac-capital.json.gz",union.LEDGER)
    latest = p.archive(mac.PRIOR,mac.MAC)
    for doc in (past,latest):
        assert all(doc[k]==result[k] for k in ("versions","risk","costs"))
    assert data["inputs"]==[probe.mac.FEED,probe.mac.s.ll.FIXED["15m"][1],probe.packets.FEED,probe.packets.fixed.FEED]
    assert {k:tuple(v) for k,v in data["windows"].items()}==chain.WINDOWS
    index = {b["feed_sha"]:b for b in data["batches"]}
    batches = [b for doc,_ in probe.inputs() for b in doc["batches"]]
    assert len(index)==len(data["batches"]) and index.keys()=={b["feed_sha"] for b in batches}
    result.update(windows=chain.WINDOWS)
    result["inputs"].extend([digest,union.LEDGER]+data["inputs"])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,probe.__file__,mac.__file__,earlier.__file__,
                                             chain.cp.__file__,chain.__file__,mac.fast.__file__,mac.fast.inside.__file__])})
    refs = {**past["periods"],**latest["periods"]}
    for name in chain.WINDOWS:
        result["periods"][name] = evaluate(name,start(name),batches,index,refs[name])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])
