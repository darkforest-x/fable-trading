"""Reconcile calendar contributions in the local 15m both long account.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.local_calendar <directory>
Cut only the sampled curve. Positions and sizing continue across boundaries.
"""
from datetime import datetime, timezone
from pathlib import Path
import sys

from . import capital as c
from . import confirmation_capital as cc
from . import demand_ablation as d
from . import depth_capital as dc
from . import local_longs as ll
from . import local_lower as lp
from . import observe as o
from . import peers as p
from . import recent as u
from . import recent_capital as uc
from . import reclaim as x

INPUT = p.ROOT/"exp-spike-local-longs-okx26-20261219-v1"/"okx26-local-longs.json.gz"
DIGEST = "1f370264ac781699ca0d26d0c4ee013722feea8fb1f9d88c0c37d08f456a032e"
ARM = "V4.2-both"
DAY = (o.millis("2026-12-16T16:00"),o.millis("2026-12-17T16:00"))


def months(start,end):
    left = start
    while left<end:
        stamp = datetime.fromtimestamp(left/1000,timezone.utc)
        y,m = stamp.year,stamp.month
        right = min(end,o.millis(f"{y+(m==12):04d}-{m%12+1:02d}-01"))
        yield (left,right)
        left = right


def segment(grid,curve,start,end):
    i,j = (int(grid.searchsorted(t)) for t in (start,end))
    assert i<j and grid[i]==start and grid[j]==end
    left,right = float(curve[i]),float(curve[j])
    return dict(start=start,end=end,before=left,after=right,change=right-left,growth=right/left-1)


def split(name,tickets,market,grid,reference):
    account = c.allocate(tickets,market,grid,sample_at=slice(None))
    curve = account.pop("sampled_equity")
    assert all(reference[k]==v for k,v in account.items())
    start,end = x.WINDOWS[name]
    monthly = [segment(grid,curve,i,j) for i,j in months(start,end)]
    assert abs(sum(r["change"] for r in monthly)+c.CAPITAL-account["end"])<1e-6
    out = dict(monthly=monthly,terminal=account["end"],trades=account["trades"],win=account["win"],
               max_dd=account["max_dd"],components=account["components"])
    if name!="preceding":
        out["common"] = segment(grid,curve,u.START,u.SPLIT)
        out["edge"] = segment(grid,curve,start,u.START) if name=="primary" else segment(grid,curve,u.SPLIT,end)
        assert abs(out["common"]["change"]+out["edge"]["change"]+c.CAPITAL-account["end"])<1e-6
        in_window = {t["event"] for t in tickets if u.START<t["time"]<=u.SPLIT}
        funded = {a["event"] for a in account["accepted"]}
        out.update(events=sorted(in_window),funded=sorted(funded&in_window))
    if name=="recent":
        out["shanghai_17"] = segment(grid,curve,*DAY)
    return out


def overlap(before,after):
    result = {}
    for key in ("events","funded"):
        left,right = set(before[key]),set(after[key])
        result[key] = dict(common=len(left&right),left_only=sorted(left-right),right_only=sorted(right-left))
    return result


def main(root):
    out = root/"okx26-local-calendar.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,_,_,fees,rolling = d.load()
    _,ledger = lp.load_local("15m",result)
    prior = p.archive(INPUT,DIGEST)
    assert all(result[k]==prior[k] for k in ("risk","costs","versions"))
    result["inputs"].append(DIGEST)
    result["sources"] = {q.name:o.sha(q) for q in map(Path,[__file__,c.__file__,ll.__file__,lp.__file__])}
    for name in x.WINDOWS:
        book = ledger["periods"][name]
        market,grid = (uc.marks(book,rolling) if name=="recent" else
                       dc.market_for(name,book["instruments"],fees))
        items = [t for t in book["tickets"] if t["event"].startswith(ARM+"/")]
        longs = ll.sides(items)
        original = prior["periods"][name]["15m"][ARM]
        records = {}
        for label,tickets in cc.groups([t for t in items if t["event"] in longs]):
            record = split(name,tickets,market,grid,original[label])
            records[label] = record
            print(name,label,[round(r["change"],2) for r in record["monthly"]],
                  [round(record[k]["change"],2) for k in ("common","edge","shanghai_17") if k in record],flush=True)
        result["periods"][name] = records
    left,right = (result["periods"][k] for k in ("primary","recent"))
    result["overlap"] = {label:overlap(left[label],right[label]) for label in left}
    print(result["overlap"]["all"])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
