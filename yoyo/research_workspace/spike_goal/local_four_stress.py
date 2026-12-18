"""Concentration and fixed-day mark attribution in the shared two-slot ablation.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.local_four_stress <directory>
Only the VVV exposure changes. The selected day is an accounting slice, never a trading feature.
"""
from pathlib import Path
import sys

from . import capital as c
from . import chart_attainable as marked
from . import chart_pooled as cp
from . import confirmation_capital as cc
from . import depth_capital as dc
from . import four_concentration as fc
from . import local_calendar as cal
from . import local_four_omit as study
from . import local_plus_four as mix
from . import observe as o
from . import peers as p
from . import recent_capital as uc
from . import reclaim as x

INPUT = p.ROOT/"exp-spike-local-four-omit-okx26-20261219-v1"/"okx26-local-four-omit.json.gz"
DIGEST = "96d1b25fe0d803ed894473777de4572cfb741eaac1a9f8b5d354ddc84970bede"


def movement(path,entry,start,end):
    """Difference between two inclusive marks. Prior exits stay banked, future entries are zero."""
    def value(at):
        return 0. if at<entry else float(path[min(len(path)-1,at-entry)])
    return value(end)-value(start)


def day(items,account,market,grid):
    segment = account["calendar"]["shanghai_17"]
    start,end = [int(grid.searchsorted(q)) for q in cal.DAY]
    assert (grid[start],grid[end])==(segment["start"],segment["end"])==cal.DAY
    orders = {a["event"]:a for a in account["accepted"]}
    skips = dict(account["skips"])
    details = []
    for t in items:
        i,j = t["i"],t["last"]
        if i>end or j<=start:
            continue
        k = t["event"]
        if k not in orders:
            if i>start:
                details.append(dict(event=k,symbol=t["symbol"],time=t["time"],skipped=skips[k],change=0.))
            continue
        a = orders[k]
        unit = min(c.RISK/t["risk"],c.CAP/t["price"])
        scale = a["units"]/unit
        path = marked.signed(t,market,grid)
        change = movement(path,i,start,end)*scale
        assert abs(path[-1]*scale-a["net"])<1e-6
        details.append(dict(event=k,model=t["model"],symbol=t["symbol"],time=t["time"],last=int(grid[j]),
                            side=t["side"],entry=t["price"],stop=t["stop"],targets=t["targets"],
                            legs=t["legs"],units=a["units"],carry=i<=start,change=change,whole=a["net"]))
    assert abs(sum(t["change"] for t in details)-segment["change"])<1e-6
    return dict(segment,details=sorted(details,key=lambda t:(t["time"],t["event"])))


def period(name,local,four,prior,fees,rolling):
    raw,alt,aliases = mix.combine(local,four)
    removed = study.omitted(raw)
    assert not aliases and sorted(removed)==prior["removed"]
    tickets = [t for t in raw if t["event"] not in removed]
    market,grid = (uc.marks(local,rolling) if name=="recent" else
                   dc.market_for(name,local["instruments"],fees))
    groups = {}
    for label,items in cc.groups(tickets):
        ref = prior["groups"][label]
        assert cal.split(name,items,market,grid,ref)==ref["calendar"]
        value = fc.stress(items,alt,market,grid,ref)
        kept = [t for t in items if t["symbol"]!=fc.OMITTED]
        if label=="matched":
            matched = {t["event"] for t in kept}
        if label.startswith("random"):
            assert matched=={t["event"] for t in kept}
        if len(kept)==len(items):
            assert all(value[k]==ref[k] for k in ("accepted","max_dd","end","components"))
        value.update(calendar=cal.split(name,kept,market,grid,value),source=cp.breakdown(value))
        if name=="recent":
            value["day"] = dict(before=day(items,ref,market,grid),after=day(kept,value,market,grid))
        groups[label] = value
    return groups


def main(root):
    out = root/"okx26-local-four-stress.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,local,four,_,_,fees,rolling = mix.load()
    original = p.archive(INPUT,DIGEST)
    assert result["inputs"]==original["inputs"][:-2]
    assert all(result[k]==original[k] for k in ("risk","versions","costs"))
    result["inputs"].append(DIGEST)
    result["omitted"] = fc.OMITTED
    result["sources"].update({q.name:o.sha(q) for q in map(Path,[__file__,fc.__file__,study.__file__,marked.__file__])})
    for name in x.WINDOWS:
        groups = period(name,local[name],four[name],original["periods"][name],fees,rolling)
        result["periods"][name] = groups
        a = groups["all"]
        print(name,a["trades"],a["win"],round(100*a["max_dd"],2),[round(v["end"],2) for v in groups.values()],
              round(a["removed_contribution"],2),round(a["reallocation"],2),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
