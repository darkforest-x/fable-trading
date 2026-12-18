"""Audit the native same-period long subset against the original allocation.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.local_longs <directory>
"""
from pathlib import Path
import sys

from . import capital as c
from . import confirmation_capital as cc
from . import demand_ablation as d
from . import depth_capital as dc
from . import four_warning as fw
from . import local_lower as ll
from . import observe as o
from . import opposing_cloud as fv
from . import radar_capital as cap
from . import recent_capital as uc
from . import reclaim as x
from . import reclaim_capital as rc
from . import structure_five_capital as a


def sides(items):
    """The side is native signal metadata known before the opening order."""
    mapping = {t["event"]:t["side"] for t in items if not t["draw"]}
    assert all(t["side"]==mapping[t["event"]] in (-1,1) for t in items)
    return {k for k,v in mapping.items() if v==1}


def allocation(before,now,longs):
    short = [a for a in before["accepted"] if a["event"] not in longs]
    short_net = sum(a["net"] for a in short)
    retained = {a["event"]:a["net"] for a in before["accepted"] if a["event"] in longs}
    current = {a["event"]:a["net"] for a in now["accepted"]}
    assert current.keys()<=longs
    new = sum(current[k] for k in sorted(current.keys()-retained.keys()))
    lost = sum(retained[k] for k in sorted(retained.keys()-current.keys()))
    resized = sum(current[k]-retained[k] for k in sorted(current.keys()&retained.keys()))
    change = rc.delta(before,now,set())
    assert abs(change["delta"]+short_net-new+lost-resized)<1e-6
    return dict(change,shorts=len(short),short_net=short_net,new_net=new,lost_net=lost,resized=resized)


def period(name,book,fees,rolling):
    market,grid = (uc.marks(book,rolling) if name=="recent" else
                   dc.market_for(name,book["instruments"],fees))
    alt = {cap.key(t):t for t in book["alternative"]}
    results = {}
    for arm in a.ARMS:
        items = [t for t in book["tickets"] if t["event"].startswith(arm+"/")]
        longs = sides(items)
        rows = {}
        for label,group in cc.groups(items):
            before = fv.value(group,alt,market,grid)
            ref = book["groups"][label][arm]
            assert all(before[k]==ref[k] for k in before)
            kept = [t for t in group if t["event"] in longs]
            if label=="matched":
                matched = {t["event"] for t in kept}
            if label.startswith("random"):
                assert matched=={t["event"] for t in kept}
            now = fv.value(kept,alt,market,grid)
            assert now["highest"]<=ref["bound"]["peak"]+1e-6
            rows[label] = dict(now,prior={k:before[k] for k in ("end","max_dd","trades","win")},
                               change=allocation(before,now,longs),attribution=fw.attribution(now,kept,grid))
        results[arm] = rows
        record = rows["all"]
        print(name,arm,record["trades"],record["win"],round(100*record["max_dd"],2),
              [round(v["end"],2) for v in rows.values()],
              round(record["change"]["short_net"],2),round(record["stress"]["end"],2),flush=True)
    return results


def main(root):
    out = root/"okx26-local-longs.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,_,_,fees,rolling = d.load()
    result["sources"] = {q.name:o.sha(q) for q in map(Path,[__file__,ll.__file__,d.__file__,
                         cc.__file__,c.__file__,fv.__file__,fw.__file__,rc.__file__])}
    for clock in ll.LOCAL:
        _,ledger = ll.load_local(clock,result)
        print(clock,flush=True)
        for name in x.WINDOWS:
            value = period(name,ledger["periods"][name],fees,rolling)
            result["periods"].setdefault(name,{})[clock] = value
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
