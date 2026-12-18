"""Allocate the three archived 15m charts under a single unmodified budget.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.chart_pooled <directory>
Only original native orders are admitted. No result labels enter priority.
"""
from collections import Counter
from pathlib import Path
import sys

from . import capital as c
from . import chart_leaders as lr
from . import chart_quarter as chart
from . import chart_warning as w
from . import confirmation_capital as cc
from . import demand_ablation as d
from . import depth_capital as dc
from . import four_warning as fw
from . import observe as o
from . import opposing_cloud as fv
from . import peers as p
from . import radar_capital as cap
from . import recent_capital as uc
from . import reclaim as x
from . import reclaim_capital as rc


def representatives(items):
    """Use entry terms, contractual horizon and the standing score tie-break at admission."""
    winners,duplicates = {},{}
    actual = [t for t in items if t["draw"]==0]
    assert len(actual)==len({t["event"] for t in actual})
    for t in sorted(actual,key=lambda t:(t["i"],-t["score"],t["event"])):
        event = t["event"]
        first = winners.setdefault(cc.contract(t),event)
        if event!=first:
            duplicates[event] = first
    return duplicates


def breakdown(account):
    count,net = Counter(),Counter()
    for a in account["accepted"]:
        arm = a["event"].split("/",1)[0]
        assert arm in chart.ARMS
        count[arm] += 1
        net[arm] += a["net"]
    assert abs(sum(net.values())+c.CAPITAL-account["end"])<1e-6
    return {s:dict(n=count[s],net=net[s]) for s in chart.ARMS}


def period(name,book,fees,rolling,base):
    market,grid = (uc.marks(book,rolling) if name=="recent" else
                   dc.market_for(name,book["instruments"],fees))
    alt = {cap.key(t):t for t in book["alternative"]}
    tickets = w.eligible(book["tickets"])
    duplicate = representatives(tickets)
    groups = {}
    for label,original in cc.groups(tickets):
        prior = {}
        for arm in chart.ARMS:
            part = [t for t in original if t["event"].startswith(arm+"/")]
            now = fv.value(part,alt,market,grid)
            assert now==base[label][arm]["account"]
            prior[arm] = {k:now[k] for k in ("candidates","trades","win","end","highest","max_dd")}
        group = [t for t in original if t["event"] not in duplicate]
        events = {t["event"] for t in group}
        assert len(group)==len(events)
        if label=="matched":
            matched = events
        if label.startswith("random"):
            assert matched==events
        account = fv.value(group,alt,market,grid)
        if label=="all":
            full = fv.value(original,alt,market,grid)
            assert all(account[k]==full[k] for k in ("accepted","end","max_dd","highest"))
            assert account["highest"]<=base[label]["union"]["ceiling"]["peak"]+1e-6
        extra = {k for k in events if not k.startswith("V3/")}
        groups[label] = dict(account,source=breakdown(account),prior=prior,
                             attribution=fw.attribution(account,group,grid),
                             impact=rc.delta(base[label]["V3"]["account"],account,extra))
    return dict(groups=groups,duplicates=duplicate)


def main(root):
    out = root/"okx26-chart-pooled.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,_,books,fees,rolling = d.load()
    previous = p.archive(lr.WARNING,lr.DIGEST)
    result["inputs"].append(lr.DIGEST)
    result["sources"] = {q.name:o.sha(q) for q in map(Path,[__file__,d.__file__,c.__file__,
                         cc.__file__,w.__file__,fv.__file__,fw.__file__,rc.__file__])}
    for name in x.WINDOWS:
        entry = period(name,books["15m"][name],fees,rolling,previous["periods"][name])
        result["periods"][name] = entry
        a = entry["groups"]["all"]
        print(name,len(entry["duplicates"]),a["candidates"],a["trades"],a["win"],
              round(a["max_dd"]*100,2),[round(r["end"],2) for r in entry["groups"].values()],
              round(a["highest"],2),a["source"],flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
