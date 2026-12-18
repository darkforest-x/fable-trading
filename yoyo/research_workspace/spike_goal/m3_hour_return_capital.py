"""Reprice only the additional M1s still active on the closed hour.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.m3_hour_return_capital <directory> <signal SHA>
The earlier veto account keeps its own two controls. Delayed parents are
matched on the new clock with their shorter horizon. No old price is paid.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import early_mac_capital as mac
from . import m3_hour_return as m
from . import mac_union as u
from . import observe as o
from . import peer_cloud_capital as pc
from . import peers as p
from . import radar_capital as cap


def partition(source,blocks):
    flags = {k:r for b in blocks for k,r in b["decisions"].items()}
    actual = {t["event"]:t for t in source["tickets"] if not t["draw"]}
    assert {k for k,t in actual.items() if t["model"].startswith("M1-")}==flags.keys()
    delayed = {r["event"]:r for b in blocks for r in b["rows"]}
    rejected = {k for k,v in flags.items() if v["skip"]}
    assert delayed.keys()<=rejected
    for k,v in delayed.items():
        t = actual[k]
        assert flags[k]["reason"]=="reopened" and t["time"]==flags[k]["original"]<v["t"]
        assert v["entry_time"]==v["t"]+o.FIVE and v["expires"]==t["time"]+(t["end_i"]-t["i"])*o.FIVE
        assert flags[k]["ready"]==v["plan_time"]>=v["t"]-m.radar.HOUR
    return pc.subset(source,actual.keys()-rejected),delayed,rejected


def values(book,market,grid):
    alt = {cap.key(t):t for t in book["alternative"]}
    return {k:chain.fv.value(items,alt,market,grid) for k,items in chain.cc.groups(book["tickets"])}


def compare(name,source,blocks,book,market,grid):
    kept,later,rejected = partition(source,blocks)
    assert set(later)=={t["event"] for t in book["tickets"] if not t["draw"]}
    merged = {k:kept[k]+book[k] for k in ("tickets","alternative")}
    assert len(merged["tickets"])==len({cap.key(t) for t in merged["tickets"]})
    original = values(source,market,grid)
    veto = values(kept,market,grid)
    result = chain.measure(name,merged,market,grid)
    for label,v in result["accounts"].items():
        v.update(impact=chain.effect(veto[label],v,set(later)),veto_end=veto[label]["end"],
                 original_end=original[label]["end"])
        if not later:
            assert all(v[k]==val for k,val in veto[label].items())
    group = dict(chain.cc.groups(book["tickets"]))
    result.update(rejected=sorted(rejected),quotes=sorted(later),replay=book,
                  paired_reopened=chain.study.paired_sample(group),veto=veto,original=original)
    v = result["accounts"]["all"]
    print(name,len(rejected),len(later),v["impact"]["added"],round(v["impact"]["net"],2),
          round(v["impact"]["delta"],2),round(v["max_dd"]*100,2),round(v["original_end"],2),
          [round(a["end"],2) for a in result["accounts"].values()],flush=True)
    return result


def shared(primary,feed,rolling,fees):
    items = [r for b in feed["batches"] if b["period"]=="recent" for r in b["rows"]]
    prev = {t["event"]:t for t in primary["tickets"] if not t["draw"]}
    split = chain.x.u.SPLIT
    chosen = [r for r in items if r["t"]<split and r["expires"]<=split]
    first = {r["event"]:prev[r["event"]] for r in chosen}
    return chain.uc.reuse_shared(primary,rolling,first,chosen,rates=fees)


def main(root,digest):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    out = root/"okx26-m3-hour-return-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    feed = p.archive(root/"okx26-m3-hour-return.json.gz",digest)
    result,opening,_ = mac.load(u.ROOT,u.SHA)
    _,_,_,fees,rolling = chain.d.load()
    rates = p.archive(chain.early.EARLY/"okx26-early-rates.json.gz",chain.early.RATES)["funding"]
    result["inputs"].append(digest)
    result["sources"].update({q.name:o.sha(q) for q in map(Path,[__file__,nt.__file__,m.__file__,mac.__file__])})
    engine = {k:result[k] for k in ("risk","costs","versions","sources","inputs")}
    caches = []
    for name in chain.WINDOWS:
        _,_,_,_,market,grid,chart,source,_,_,_ = opening(name)
        blocks = [b for b in feed["batches"] if b["period"]==name]
        partition(chart,blocks)
        prices = rates if name in chain.early.history.WINDOWS else fees
        overlap = None
        if name=="recent":
            prices = rolling["funding"]
            overlap = shared(result["periods"]["primary"]["replay"],feed,rolling,fees)
        book,used = cap.period(name,feed,prices,root,engine,arms=(),reuse=chain.rc.actuals(source,overlap),
                               partial=True,tradables=feed["symbols"],windows=chain.WINDOWS,binary_btc=True)
        chain.instruments(source,book)
        caches.extend(used)
        result["periods"][name] = compare(name,chart,blocks,book,market,grid)
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for cache in caches:
        cache.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])
