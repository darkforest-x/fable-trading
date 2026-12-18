"""Use the first eligible V3 plan in each observed origin quarter.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.week_first <directory> <direct capital sha>
The selection key uses only the origin timestamp, model and closed decision clock.
Later arrivals are annotated for diagnostics only. All execution records are immutable.
"""
from collections import Counter
from pathlib import Path
import sys

from . import capital as c
from . import chart_capacity as mk
from . import chart_leaders as lr
from . import chart_warning as w
from . import confirmation_capital as cc
from . import demand_ablation as d
from . import depth_capital as dc
from . import four_warning as fw
from . import local_calendar as cal
from . import local_paired_costs as costs
from . import observe as o
from . import opposing_cloud as fv
from . import peers as p
from . import radar_capital as cap
from . import recent_capital as uc
from . import reclaim as x

INPUT = p.ROOT/"exp-spike-week-five-okx26-20261219-v1"/"okx26-week-five-capital.json.gz"
SIGNALS = "5aefeb50877ae62a58567a1dfbd1a448a35fa93b2d3fac9ef7ccb5ab40ebda2e"


def key(t):
    arm,symbol,week,model,origin = t["event"].split("/")
    assert arm=="V3" and symbol==t["symbol"] and model==t["model"]!="M2-D"
    stamp = int(origin)*1000
    assert stamp%o.FIVE==0 and stamp<t["time"]-o.FIVE
    return symbol,week,model,stamp//o.QUARTER


def select(before,direct):
    selected,seen = {},set()
    orders = [(t["time"],priority,t["event"],key(t)) for priority,items in enumerate((before,direct))
              for t in items if not t["draw"]]
    for at,source,event,k in sorted(orders):
        assert (source,k) not in seen
        seen.add((source,k))
        if k not in selected:
            selected[k] = (at,source,event)
    # Every earlier prefix must choose the same order and tie break.
    for at,source,event,k in orders:
        assert selected[k] <= (at,source,event)
    return selected


def assemble(baseline,direct):
    views = [baseline,direct]
    rows = [[t for t in w.eligible(book["tickets"]) if t["event"].startswith("V3/")] for book in views]
    chosen = select(*rows)
    history = [{key(t):t for t in group if not t["draw"]} for group in rows]
    picks,kinds = {},{}
    for k,(at,source,event) in chosen.items():
        assert history[source][k]["event"]==event and event not in picks
        picks[event] = source
        later = history[1-source].get(k)
        kinds[event] = (("only15","only5")[source] if later is None else "tie" if later["time"]==at
                        else ("first15","first5")[source])
    book = {}
    for field in ("tickets","alternative"):
        book[field] = [t for j,v in enumerate(views) for t in v[field] if picks.get(t["event"])==j]
        assert len(book[field])==len({cap.key(t) for t in book[field]})
    assert len(chosen)==sum(not t["draw"] for t in book["tickets"])
    return rows,book,picks,kinds


def compare(name,base,direct,reference,fees,rolling):
    rows,book,picks,kinds = assemble(base,direct)
    instruments = dict(base["instruments"])
    for symbol,meta in direct["instruments"].items():
        assert instruments.setdefault(symbol,meta)["ohlc_sha256"]==meta["ohlc_sha256"]
    market,grid = (uc.marks(dict(instruments=instruments),rolling) if name=="recent" else
                   dc.market_for(name,instruments,fees))
    for source,old in enumerate((base,direct)):
        flags = {cap.key(t):t for t in old["alternative"]}
        for label,items in cc.groups(rows[source]):
            prior = direct["accounts"][label] if source else reference[label]["V3"]["account"]
            check = fv.value(items,flags,market,grid)
            assert all(prior[k]==v for k,v in check.items())
    accounts = {}
    groups = dict(cc.groups(book["tickets"]))
    alt = {cap.key(t):t for t in book["alternative"]}
    for label,items in groups.items():
        actual = fv.value(items,alt,market,grid)
        paths = {t["event"]:mk.fractions(t,market,grid) for t in items}
        bound = mk.compute(items,paths)
        assert len(paths)==len(items) and actual["highest"]<=bound["peak"]+1e-6
        assert actual["end"]<=bound["end"]+1e-6
        counts,net = Counter(),Counter()
        for a in actual["accepted"]:
            k = kinds[a["event"]]
            counts[k] += 1
            net[k] += a["net"]
        assert abs(c.CAPITAL+sum(net.values())-actual["end"])<1e-6
        accounts[label] = dict(actual,counts=dict(counts),net_by_origin=dict(net),bound=bound,
                               attribution=fw.attribution(actual,items,grid),calendar=cal.split(name,items,market,grid,actual),
                               end15=reference[label]["V3"]["account"]["end"],end5=direct["accounts"][label]["end"])
    eligible = {t["event"] for t in groups["matched"]}
    pairs = costs.pairs(groups,eligible)
    a = accounts["all"]
    print(name,a["candidates"],a["trades"],a["win"],round(a["max_dd"]*100,2),
          [round(s["end"],2) for s in accounts.values()],round(a["bound"]["peak"],2),flush=True)
    return dict(picks=picks,kinds=kinds,counts=dict(Counter(kinds.values())),accounts=accounts,paired=pairs)


def main(root,digest):
    out = root/"okx26-week-first.json.gz"
    if out.exists():
        raise FileExistsError(out)
    direct = p.archive(INPUT,digest)
    assert SIGNALS in direct["inputs"]
    original = p.archive(lr.WARNING,lr.DIGEST)
    result,_,books,fees,rolling = d.load()
    assert all(direct[k]==original[k]==result[k] for k in ("risk","versions","costs"))
    result["inputs"].extend([digest,lr.DIGEST])
    result["sources"] = {q.name:o.sha(q) for q in map(Path,[__file__,c.__file__,cc.__file__,fv.__file__,
                          d.__file__,mk.__file__,cal.__file__,fw.__file__,costs.__file__])}
    for name in x.WINDOWS:
        result["periods"][name] = compare(name,books["15m"][name],direct["periods"][name],
                                          original["periods"][name],fees,rolling)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])
