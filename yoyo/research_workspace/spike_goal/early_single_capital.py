"""Link earlier fixed single-side observations to weekly first arrivals.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.early_single_capital <directory> <signal SHA>
Apply the original valid-quote grid to observers. No hypothetical V4 cash
flows are created. Replay the registered later windows before moving back.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import after_mid as mid
from . import capital as c
from . import early_single as signals
from . import early_week_capital as early
from . import local_m1_echo as echo
from . import mac_m2_echo as mac
from . import observe as o
from . import peer_cloud_capital as pc
from . import peers as p
from . import single_m2_echo as fast
from . import week_lower as lower


def watch(feed,name,grid):
    """Map already quoted M1-C sweeps onto the account grid with preannounced expiry."""
    raw = dict(batches=[dict(b,rows=[r for r in b["rows"] if r["arm"]=="V4.2" and
                          r["model"]=="M1-C" and r["swept"]]) for b in feed["batches"] if b["period"]==name])
    valid,skips = early.lb.executable(raw)
    records = []
    for b in valid["batches"]:
        for r in b["rows"]:
            price = r["entry"]
            at,end = map(int,grid.searchsorted([r["entry_time"],r["expires"]]))
            assert r["side"]==1 and grid[at]==r["entry_time"]==r["t"]+o.FIVE and grid[end]==r["expires"]
            digits = 10 if r["symbol"]=="PEPE-USDT-SWAP" else 7
            targets = [round(v*price/price,digits) for v in r["levels"][1:]]
            records.append(dict(event=r["event"],model=r["model"],score=r["score"],side=1,symbol=r["symbol"],
                                i=at,end_i=end,time=r["entry_time"],draw=0,price=price,targets=targets))
    assert len(records)==len({t["event"] for t in records})
    return dict(tickets=records),skips


def cohort(observed,weekly):
    return echo.links(observed["tickets"],weekly["tickets"],arm="V4.2",models=("M2-A",))


def reconcile(name,record,a,b,observed,market,grid,feeds,picks):
    parents,aliases = cohort(observed,b)
    assert (parents,aliases)==(record["parents"],record["aliases"])
    assert sorted(t["event"] for t in observed["tickets"])==record["observed"]
    info = fast.references(name,feeds,picks,observed,b,parents)
    assert info==record["reference"]
    merged,copies = chain.extend(a,b,parents)
    assert copies==record["copies"]
    chain.check_book(merged,record["accounts"],market,grid)
    assert fast.details(record,pc.subset(b,set(parents)),info,market,grid)==record["details"]
    return dict(observed=len(observed["tickets"]),linked=len(parents),funded=record["accounts"]["all"]["impact"]["added"])


def main(root,digest):
    out = root/"okx26-early-single-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening = chain.load(mid.EARLY)
    older = p.archive(root/"okx26-early-single.json.gz",digest)
    earlier = p.archive(signals.WEEK,signals.SHA)
    original = p.archive(mac.INPUT,mac.DIGEST)
    prior = p.archive(*signals.ll.FIXED["15m"])
    recent = p.archive(chain.study.BASE,chain.study.PRIOR)
    extra = p.archive(chain.HIST/"okx26-early-week-capital.json.gz",mid.EARLY)
    result.update(windows=signals.e.history.WINDOWS,verified={})
    result["inputs"].extend([digest,signals.SHA,mac.DIGEST,signals.ll.FIXED["15m"][1]])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,signals.__file__,early.__file__,
                        mid.__file__,pc.__file__,early.lb.__file__,echo.__file__,fast.__file__,fast.inside.__file__])})
    feeds = lower.sources(result)
    for name in fast.x.WINDOWS:
        a,b,_,_,market,grid = opening(name)
        observed,_ = watch(prior,name,grid)
        result["verified"][name] = reconcile(name,original["periods"][name],a,b,observed,market,grid,
                                              feeds,recent["periods"][name]["picks"])
    print(result["verified"],flush=True)
    assert signals.SHA in older["inputs"] and all(older[k]==earlier[k] for k in ("symbols","first","windows"))
    feeds = [[dict(b,rows=b[key]) for b in earlier["batches"]] for key in signals.e.CLOCKS]
    for name in result["windows"]:
        a,b,left,_,market,grid = opening(name)
        observed,skips = watch(older,name,grid)
        parents,aliases = cohort(observed,b)
        picks = extra["periods"][name]["picks"]
        selected,excluded = early.plans(feeds,name)
        assert picks=={r["event"]:r["source"] for r in selected} and excluded==extra["periods"][name]["excluded"]
        info = fast.references(name,feeds,picks,observed,b,parents)
        record = chain.evaluate(name,a,b,left,market,grid,parents)
        stats = fast.details(record,pc.subset(b,set(parents)),info,market,grid)
        record.update(reference=info,observed=sorted(t["event"] for t in observed["tickets"]),
                      parent_count=len(set(parents.values())),aliases=aliases,details=stats,excluded=skips)
        print(name,len(record["observed"]),record["parent_count"],stats["all"]["signals"],flush=True)
        result["periods"][name] = record
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])
