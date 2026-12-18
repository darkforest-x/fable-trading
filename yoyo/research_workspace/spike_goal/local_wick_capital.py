"""Measure native anchor changes with common V4.2 plans and matching random clocks held fixed.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.local_wick_capital <directory> <feed digest>
Preserve a prior receipt and its draws only when the full request is unchanged.
The extension denominator is confirmed tradable M1-C plans, never arbitrary touches.
"""
from pathlib import Path
import sys

from . import capital as c
from . import confirmation_capital as cc
from . import demand_ablation as d
from . import depth_capital as dc
from . import four_hour_capital as h
from . import local_boxes_capital as lb
from . import local_lower as ll
from . import lower_paid as lp
from . import monday_reclaim_capital as mc
from . import observe as o
from . import opposing_cloud as fv
from . import peers as p
from . import radar_capital as cap
from . import recent_capital as uc
from . import reclaim as x
from . import reclaim_capital as rc
from . import structure_five_capital as sc


def contract(row):
    return tuple(row[k] for k in ("symbol","model","side","entry_time","entry","expires","score"))+tuple(row["levels"])


def separate(before,after):
    old,now = [{r["event"]:contract(r) for r in values} for values in (before,after)]
    assert len(old)==len(before) and len(now)==len(after)
    shared = {k for k in old.keys()&now.keys() if old[k]==now[k]}
    return shared,sorted(old.keys()-shared),sorted(now.keys()-shared)


def rows(data,name):
    return [t for b in data["batches"] if b["period"]==name for t in b["rows"]]


def combine(old,increment,shared):
    retained = {k:[t for t in old[k] if t["event"] in shared] for k in ("tickets","alternative")}
    assert {t["event"] for t in retained["tickets"] if not t["draw"]}==shared
    return mc.joined(dict(retained,instruments=old["instruments"]),increment)


def compare(name,old,book,reference,before,after,fees,rolling,added):
    market,grid = (uc.marks(book,rolling) if name=="recent" else
                   dc.market_for(name,book["instruments"],fees))
    alt = {cap.key(t):t for t in old["alternative"]}
    for label,group in cc.groups(old["tickets"]):
        for arm in sc.ARMS:
            baseline = fv.value([t for t in group if t["event"].startswith(arm+"/")],alt,market,grid)
            assert all(baseline[k]==reference[label][arm]["account"][k] for k in baseline)
    sc.inspect(name,book,reference,after,fees,rolling)
    for label,group in book["groups"].items():
        for arm in sc.ARMS:
            base = reference[label][arm]["account"]
            group[arm]["impact"] = rc.delta(base,group[arm],set(added))
    result = {}
    for arm in sc.ARMS:
        pairs = {}
        for ledger,events,key in ((old,before,"last"),(book,after,"extreme")):
            ids = {r["event"]:r for r in events if r["arm"]==arm and r["model"]=="M1-C" and r["swept"]}
            items = [t for t in ledger["tickets"] if t["event"] in ids]
            flags = {cap.key(t):t for t in ledger["alternative"]}
            rec = lp.value(ids,items,market,grid,flags)
            assert rec["payments"]==ledger["extension"][arm]
            pairs[key] = rec
        result[arm] = pairs
    return result


def main(root,digest):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    out = root/"okx26-local-wick-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    feed = p.archive(root/"okx26-local-wick.json.gz",digest)
    result,_,books,fees,rolling = d.load()
    original,ledger = ll.load_local("15m",result)
    assert feed["input"]==ll.LOCAL["15m"][1] and feed["period"]=="m15"
    base,dropped = lb.executable(original)
    assert dropped==ledger["excluded"]
    data,excluded = lb.executable(feed)
    diff = {n:separate(rows(base,n),rows(data,n)) for n in x.WINDOWS}
    delta = dict(data,batches=[dict(b,rows=[r for r in b["rows"] if r["event"] not in diff[b["period"]][0]])
                               for b in data["batches"]])
    result["inputs"].append(digest)
    engine = dict(versions=result["versions"],inputs=result["inputs"],
                  sources={q.name:o.sha(q) for q in map(Path,[__file__,nt.__file__,c.__file__,cc.__file__,
                      cap.__file__,h.__file__,sc.__file__,rc.__file__,lp.__file__,lb.__file__,mc.__file__,
                      d.__file__,fv.__file__,uc.__file__])})
    result.update(engine=engine,seed=20261219,excluded=excluded)
    caches = []
    for name in x.WINDOWS:
        old = ledger["periods"][name]
        keep,removed,added = diff[name]
        rates,common,shared = fees,set(),None
        if name=="recent":
            rates = rolling["funding"]
            earlier = result["periods"]["primary"]["increment"]
            shared,common = h.rolling_reuse(earlier,delta,rolling,fees)
        replay,used = cap.period(name,delta,rates,root,engine,arms=(),windows=x.WINDOWS,partial=True,
            reuse=rc.actuals(books["15m"][name],rc.actuals(old,shared)),tradables=data["symbols"])
        caches.extend(used)
        assert common<=set(replay["reused"])
        book = combine(old,replay,keep)
        ref = {label:{arm:dict(account=group[arm]) for arm in sc.ARMS} for label,group in old["groups"].items()}
        tags = compare(name,old,book,ref,rows(base,name),rows(data,name),fees,rolling,added)
        result["periods"][name] = dict(increment=replay,common=len(keep),removed=removed,added=added,
                                       groups=book["groups"],extension=tags)
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for cache in caches:
        cache.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])
