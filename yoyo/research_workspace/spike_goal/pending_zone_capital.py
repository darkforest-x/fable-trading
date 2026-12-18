"""Settle two stage-two alert triggers with the same native orders and budget.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.pending_zone_capital <directory> <feed digest>
Neither historical price sampling nor the frozen research panel replicates
production watchlist order and intrabar tick delivery.
"""
from collections import Counter
from pathlib import Path
import sys

from . import capital as c
from . import chart_capacity as mk
from . import confirmation_capital as cc
from . import demand_ablation as d
from . import depth_capital as dc
from . import four_hour_capital as h
from . import four_warning as fw
from . import local_boxes_capital as lb
from . import observe as o
from . import opposing_cloud as fv
from . import peers as p
from . import pending_zone as z
from . import radar_capital as cap
from . import recent_capital as uc
from . import reclaim as x
from . import reclaim_capital as rc


def cohorts(rows):
    before,after = [{r["watch"]:r for r in rows if r["arm"]==arm} for arm in z.ARMS]
    assert len(before)+len(after)==len(rows)
    overlap = sorted(before.keys()&after.keys())
    for event in overlap:
        a,b = before[event],after[event]
        assert all(a[k]==b[k] for k in ("symbol","msb","model","side","breadth","levels"))
    delay = Counter("earlier" if after[e]["t"]<before[e]["t"] else
                    "same" if after[e]["t"]==before[e]["t"] else "later" for e in overlap)
    return dict(only_deep=sorted(before.keys()-after.keys()),only_zone=sorted(after.keys()-before.keys()),
                shared=overlap,timing=dict(delay))


def account(name,book,rows,fees,rolling,arms):
    market,grid = (uc.marks(book,rolling) if name=="recent" else
                   dc.market_for(name,book["instruments"],fees))
    alt = {cap.key(t):t for t in book["alternative"]}
    tags = {r["event"] for r in rows if r["model"]=="M1-C" and r["swept"]}
    for arm in arms:
        items = [t for t in book["tickets"] if t["event"].startswith(arm+"/")]
        records = {}
        for label,group in cc.groups(items):
            if label=="matched":
                matched = {t["event"] for t in group}
            if label.startswith("random"):
                assert matched=={t["event"] for t in group}
            actual = fv.value(group,alt,market,grid)
            original = book["accounts"][arm][label]
            assert all(actual[k]==v for k,v in original.items() if k in actual)
            paths = {t["event"]:mk.fractions(t,market,grid) for t in group}
            bound = mk.compute(group,paths)
            assert actual["highest"]<=bound["peak"]+1e-6 and actual["end"]<=bound["end"]+1e-6
            records[label] = dict(actual,bound=bound,attribution=fw.attribution(actual,group,grid),
                                  net_r=sum(t["net_r"] for t in group))
        book["accounts"][arm] = records
        book.setdefault("extension",{})[arm] = cc.targets([t for t in items if t["event"] in tags])
        a = records["all"]
        print(name,arm,a["candidates"],a["trades"],a["win"],round(a["max_dd"]*100,2),
              [round(v["end"],2) for v in records.values()],round(a["bound"]["peak"],2),flush=True)


def attach_coverage(feed,parent):
    """Reuse the original first tradable timestamps from the verified peer calendar."""
    assert feed["symbols"]==parent["symbols"] and feed["windows"]==parent["windows"]
    assert all(s in parent["first"] and "5m" in parent["first"][s] for s in feed["symbols"])
    return dict(feed,first=parent["first"])


def run(root,digest):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    out = root/"okx26-pending-zone-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    feed = p.archive(root/"okx26-pending-zone.json.gz",digest)
    assert feed["native"]["alert"]==z.ALERT_SHA and feed["input"]==z.lp.LOCAL["5m"][1]
    original = p.archive(z.SOURCE,feed["input"])
    eligible,excluded = lb.executable(attach_coverage(feed,original))
    result,_,books,fees,rolling = d.load()
    inputs = [digest,feed["input"],*result["inputs"]]
    engine = dict(versions=result["versions"],inputs=inputs,sources={q.name:o.sha(q) for q in map(Path,
        [__file__,nt.__file__,c.__file__,cap.__file__,cc.__file__,mk.__file__,fv.__file__,uc.__file__,
         rc.__file__,h.__file__,fw.__file__,d.__file__,lb.__file__])})
    result.update(engine=engine,seed=20261219,excluded=excluded)
    caches = []
    for name in x.WINDOWS:
        shared,common,rates = None,set(),fees
        if name=="recent":
            rates = rolling["funding"]
            shared,common = h.rolling_reuse(result["periods"]["primary"],eligible,rolling,fees)
        reuse = rc.actuals(books["15m"][name],rc.actuals(books["4H"][name],shared))
        book,used = cap.period(name,eligible,rates,root,engine,arms=z.ARMS,reuse=reuse,windows=x.WINDOWS,
                               partial=True,tradables=eligible["symbols"])
        caches.extend(used)
        assert common<=set(book["reused"])
        rows = [r for b in eligible["batches"] if b["period"]==name for r in b["rows"]]
        book["cohorts"] = cohorts(rows)
        account(name,book,rows,fees,rolling,z.ARMS)
        result["periods"][name] = book
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for cache in caches:
        cache.unlink()


if __name__=="__main__":
    run(Path(sys.argv[1]),sys.argv[2])
