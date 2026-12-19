"""How far could withholding all entries on arbitrary NY dates possibly go?

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_day_bound <directory>
Hindsight bound only. Retain the prior optimistic ranking at each active clock.
Going quiet never releases existing positions, even across a date boundary.
"""
from collections import defaultdict
from datetime import datetime
from itertools import groupby
from pathlib import Path
import sys

import numpy as np

from yoyo.monitor import monday_fib as ny
from . import after_m1 as chain
from . import capital as c
from . import chart_attainable as hull
from . import mac_priority_bound as priority
from . import mac_relative_day as pool
from . import mac_strong_m4 as m
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-priority-bound-okx26-20261219-v1"/"okx26-mac-priority-bound.json.gz"
DIGEST = "797289d0908cacafcae9d9ac256f132b300c52a069737823f60c5c638a96d583"


def date_of(quote):
    """A plan belongs to the local date of the completed signal, before the quote."""
    return datetime.fromtimestamp((quote-o.FIVE)/1000,ny.ZONE).date().isoformat()


def combine(left,right):
    """After a quiet day, a surviving pair predates the day under either branch."""
    result = dict(left)
    for held,points in right.items():
        if held not in result:
            result[held] = points
        elif len(held)<2:
            result[held] = hull.vertices({**result[held],**points})
        else:
            assert result[held].keys()==points.keys()
    return result


def block(states,items,paths,sizes,a,z,batch=()):
    """Common-time signed marks over [a,z), including flat tails after settlement."""
    marks,exposure = {},{}
    for j in set(batch).union(*states):
        i = a-items[j]["i"]
        assert 0<=i<len(sizes[j])
        seq = paths[j][i:i+z-a]
        if len(seq)<z-a:
            seq = np.pad(seq,(0,z-a-len(seq)),mode="edge")
        marks[j] = seq
        exposure[j] = sizes[j][i]
    relaxed = 0
    if batch:
        states,relaxed = priority.force(states,items,batch,marks,exposure)
    peak = 0.
    for held,points in states.items():
        values = np.asarray(list(points))
        equity = values[:,0,None]
        for idx,j in enumerate(held):
            equity = equity+values[:,idx+1,None]*marks[j]
        peak = max(peak,float(equity.max()))
    return hull.settle(states,items,paths,z),peak,relaxed


def solve(items,paths,sizes,dates):
    """Choose once per date, with no hindsight order identities retained."""
    by_time = defaultdict(list)
    for j,t in enumerate(items):
        assert t["last"]>t["i"] and len(paths[j])-1==len(sizes[j])==t["last"]-t["i"]
        by_time[t["i"]].append(j)
    stamps = sorted(by_time)
    assert all(dates[a]<=dates[b] for a,b in zip(stamps,stamps[1:]))
    end = max((t["last"] for t in items),default=0)
    following = dict(zip(stamps,stamps[1:]+[end+1]))
    states = {():{(c.CAPITAL,):None}}
    peak,width,relaxed,days = c.CAPITAL,1,0,0
    for _,group in groupby(stamps,key=dates.__getitem__):
        active = list(group)
        days += 1
        quiet,mark,_ = block(states,items,paths,sizes,active[0],following[active[-1]])
        peak = max(peak,mark)
        for a in active:
            states,mark,extra = block(states,items,paths,sizes,a,following[a],by_time[a])
            peak = max(peak,mark)
            relaxed += extra
        states = combine(states,quiet)
        width = max(width,sum(map(len,states.values())))
    assert set(states)=={()}
    final = max(states[()])[0]
    assert c.CAPITAL<=final<=peak+1.e-6
    return dict(peak=peak,end=final,relaxations=relaxed,boundary_width=width,days=days,clocks=len(stamps))


def load():
    result,start,_ = m.restore(pool.LEDGER)
    old = p.archive(SOURCE,DIGEST)
    assert old["hindsight_only"] and old["inputs"]==result["inputs"]
    assert old["sources"]["mac_priority_bound.py"]==o.sha(Path(priority.__file__))
    assert all(result[k]==old[k] for k in ("costs","versions","risk"))
    result["inputs"].append(DIGEST)
    result["hindsight_only"] = True
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,m.__file__,pool.__file__,ny.__file__,
                priority.__file__,c.__file__,chain.__file__,chain.cc.__file__,hull.__file__,hull.e.__file__])})
    return result,start,old


def main(root):
    out = root/"okx26-mac-day-bound.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,old = load()
    for name in chain.WINDOWS:
        book,ref,market,grid = start(name)
        record = {}
        for label,items in chain.cc.groups(book["tickets"]):
            paths = [hull.signed(t,market,grid) for t in items]
            sizes = [priority.exposure(t,market) for t in items]
            assert all(t["time"]==grid[t["i"]] for t in items)
            dates = {t["i"]:date_of(t["time"]) for t in items}
            value = solve(items,paths,sizes,dates)
            base = old["periods"][name][label]
            assert all(v==ref[label][k] for k,v in base["original"].items())
            assert base["clocks"]==value["clocks"]
            assert all(value[k]>=base[k]-1.e-5 for k in ("peak","end"))
            record[label] = dict(value,mandatory=base)
        result["periods"][name] = record
        print(name,[(k,round(v["end"],2),round(v["peak"],2),v["relaxations"])
                    for k,v in record.items()],flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
