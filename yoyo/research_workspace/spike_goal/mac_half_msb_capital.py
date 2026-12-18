"""Replay the existing M30 M2-A book after a strictly earlier native M1-C watch.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_half_msb_capital <directory> <sha>
The MSB radar is a watch only. Never require a subsequent V4 quote or backfill
the watch time from a historical annotation. Keep the existing V3 fills.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_half_echo as base
from . import mac_half_msb as probe
from . import observe as o
from . import peers as p

PRIOR = p.ROOT/"exp-spike-mac-half-echo-okx26-20261219-v1"/"okx26-mac-half-echo.json.gz"
SHA = "1375acc73f9ebea93a47aa876ae4e39df1385b1e516be37645e221d71b4bb259"
STEP = probe.mac.half.STEP


def watches(name,feed,index,grid):
    start,end = chain.WINDOWS[name]
    result = {}
    for batch in feed["batches"]:
        if batch["period"]!=name:
            continue
        src = index[batch["feed_sha"]]
        assert batch["half_sha"]==src["half_sha"] and len(batch["rows"])==src["active_rows"]
        expiry = min(end,batch["expires"])
        for w in src["watches"]:
            if not start<=w["t"]<end:
                continue
            assert batch["start"]<w["t"]<=expiry and w["msb"]<=w["t"]
            key = w["event"]
            if key in result:
                assert result[key]["time"]<=w["t"]
                continue
            j = int(grid.searchsorted(expiry))
            assert grid[j]==expiry
            result[key] = dict(w,week=batch["week"],end_i=j,time=w["t"],draw=0,targets=[None,w["upper"]])
    return result


def links(watch,weekly):
    """Select the last visible watch strictly before the V3 decision, including on ties."""
    followers = [t for t in weekly["tickets"] if not t["draw"] and t["side"]==1 and t["model"]=="M2-A"]
    aliases = chain.cp.representatives(followers)
    parents = {}
    for t in followers:
        if t["event"] in aliases:
            continue
        prior = [r for r in watch.values() if r["time"]<t["time"]-o.FIVE and
                 r["symbol"]==t["symbol"] and r["end_i"]==t["end_i"]]
        if prior:
            best = min(prior,key=lambda r:(-r["time"],-r["score"],r["event"]))
            parents[t["event"]] = best["event"]
    return parents,aliases


def evaluate(name,inputs,index,prior):
    raw,left,_,_,market,grid,feed,ledger = inputs
    weekly = base.standard.weekly(ledger)
    observed,_ = base.mac.old.watch(feed,name,grid)
    old,aliases = base.mac.old.cohort(observed,weekly)
    assert (old,aliases)==(prior["parents"],prior["aliases"])
    assert sorted(r["event"] for r in observed["tickets"])==prior["observed"]
    book,copies = chain.extend(raw,weekly,old)
    assert copies==prior["copies"]
    chain.check_book(book,prior["accounts"],market,grid)
    watch = watches(name,feed,index,grid)
    for r in observed["tickets"]:
        w = watch[r["event"]]
        assert w["time"]<=r["time"]-o.FIVE and w["symbol"]==r["symbol"]
    parents,duplicates = links(watch,weekly)
    assert duplicates==aliases and old.keys()<=parents.keys()
    info = base.mac.fast.references(name,[feed["batches"]],dict.fromkeys(parents,0),
                dict(tickets=list(watch.values())),weekly,parents,clocks=("30m",))
    for k,r in info.items():
        w = watch[parents[k]]
        assert r["earlier"]==w["t"]<r["decision"] and r["decision"]%STEP==0
        assert r["box"]["ready"]<=r["decision"] and w["week"]==k.split("/")[2]
    record = chain.evaluate(name,raw,weekly,left,market,grid,parents)
    stats = base.mac.fast.details(record,base.mac.pc.subset(weekly,set(parents)),info,market,grid)
    record.update(reference=info,observed=watch,aliases=duplicates,details=stats,
                  prior_observed=len(prior["observed"]),added=sorted(parents.keys()-old.keys()))
    for label,v in record["accounts"].items():
        prev = prior["accounts"][label]
        v.update(quoted_end=prev["end"],quoted_delta=v["end"]-prev["end"])
        if old.keys()==parents.keys():
            assert v["accepted"]==prev["accepted"] and v["end"]==prev["end"]
    print(name,len(watch),len(parents),stats["all"]["funded"]["n"],stats["all"]["signals"]["paid_final"],flush=True)
    return record


def main(root,digest):
    out = root/"okx26-mac-half-msb-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = base.load()
    data = p.archive(root/"okx26-mac-half-msb.json.gz",digest)
    prior = p.archive(PRIOR,SHA)
    assert all(prior[k]==result[k] for k in ("versions","risk","costs","inputs"))
    assert {k:tuple(v) for k,v in prior["windows"].items()}==result["windows"]
    assert data["inputs"]==[base.data.FEED,base.data.fixed.FEED]
    assert {k:tuple(v) for k,v in data["windows"].items()}==chain.WINDOWS
    index = {b["feed_sha"]:b for b in data["batches"]}
    assert len(index)==len(data["batches"])
    result["inputs"].extend([SHA,digest])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,probe.__file__,base.__file__,chain.cp.__file__])})
    for name in chain.WINDOWS:
        result["periods"][name] = evaluate(name,start(name),index,prior["periods"][name])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])
