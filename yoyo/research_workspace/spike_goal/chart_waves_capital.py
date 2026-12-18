"""Settle only active older waves, retaining the original controls for every unaffected plan.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.chart_waves_capital <directory> <feed sha>
"""
from pathlib import Path
import sys

from . import capital as c
from . import chart_leaders as lr
from . import chart_quarter as chart
from . import chart_warning as w
from . import confirmation_capital as cc
from . import demand_ablation as d
from . import depth_capital as dc
from . import four_hour_capital as h
from . import local_boxes_capital as lb
from . import monday_reclaim_capital as mc
from . import observe as o
from . import opposing_cloud as fv
from . import peers as p
from . import pending_zone_capital as z
from . import radar_capital as cap
from . import recent_capital as uc
from . import reclaim as x
from . import reclaim_capital as rc


def join(base,changed,fresh):
    keep = {key:[t for t in w.eligible(base[key]) if t["event"] not in changed]
            for key in ("tickets","alternative")}
    return mc.joined(dict(keep,instruments=base["instruments"]),fresh)


def compare(name,base,extra,feed,original,fees,rolling):
    changed = set(feed["differences"][name])
    rows = [r for b in feed["batches"] if b["period"]==name for r in b["rows"]]
    book = join(base,changed,extra)
    ids = {t["event"] for t in book["tickets"] if not t["draw"]}
    assert ids=={r["event"] for r in rows}
    added = {t["event"] for t in extra["tickets"] if not t["draw"]}
    assert added<=changed
    book["accounts"] = {arm:{k:{} for k,_ in cc.groups([])} for arm in chart.ARMS}
    z.account(name,book,rows,fees,rolling,chart.ARMS)
    market,grid = (uc.marks(book,rolling) if name=="recent" else
                   dc.market_for(name,book["instruments"],fees))
    alt = {cap.key(t):t for t in base["alternative"]}
    for label,group in cc.groups(w.eligible(base["tickets"])):
        for arm in chart.ARMS:
            old = original[label][arm]["account"]
            assert old==fv.value([t for t in group if t["event"].startswith(arm+"/")],alt,market,grid)
            now = book["accounts"][arm][label]
            now.update(prior_end=old["end"],delta=rc.delta(old,now,added))
    return dict(increment=extra,accounts=book["accounts"],extension=book["extension"],
                replaced=sorted(changed&{t["event"] for t in w.eligible(base["tickets"])}))


def run(root,digest):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    out = root/"okx26-chart-waves-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    raw = p.archive(root/"okx26-chart-waves.json.gz",digest)
    data,excluded = lb.executable(raw)
    delta = dict(data,batches=[dict(b,rows=[t for t in b["rows"] if t.get("older")]) for b in data["batches"]])
    previous = p.archive(lr.WARNING,lr.DIGEST)
    result,_,books,fees,rolling = d.load()
    engine = dict(versions=result["versions"],inputs=[digest,lr.DIGEST,*result["inputs"]],
                  sources={q.name:o.sha(q) for q in map(Path,[__file__,nt.__file__,z.__file__,lb.__file__,
                      c.__file__,d.__file__,cap.__file__,h.__file__,rc.__file__,mc.__file__,fv.__file__])})
    result.update(engine=engine,seed=20261219,excluded=excluded)
    caches = []
    for name in x.WINDOWS:
        base = books["15m"][name]
        shared,common,rates = None,set(),fees
        if name=="recent":
            rates = rolling["funding"]
            earlier = result["periods"]["primary"]["increment"]
            shared,common = h.rolling_reuse(earlier,delta,rolling,fees)
        added,used = cap.period(name,delta,rates,root,engine,arms=(),reuse=rc.actuals(base,shared),
                                windows=x.WINDOWS,partial=True,tradables=data["symbols"])
        caches.extend(used)
        assert common<=set(added["reused"])
        result["periods"][name] = compare(name,base,added,data,previous["periods"][name],fees,rolling)
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for cache in caches:
        cache.unlink()


if __name__=="__main__":
    run(Path(sys.argv[1]),sys.argv[2])
