"""Hindsight upper bound for common daily long and short participation decisions.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_day_direction <directory>
Do not save any daily choice or future ticket identity. A day can suppress
either side independently. Every compatible seat must fill on an enabled
side, but the within-clock ordering is allowed to know all outcomes.
"""
from collections import defaultdict
from itertools import groupby
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_day_bound as base
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-day-bound-okx26-20261219-v1"/"okx26-mac-day-bound.json.gz"
DIGEST = "0bbe6cd7c3dc320f180f5ce2ed061b06b0a8ed93e662e264ec56d4befbb728af"


def merge(branches):
    """Never discard distinct bases for a live pair. Compress only after a release."""
    result = defaultdict(dict)
    for states in branches:
        for held,points in states.items():
            result[held].update(points)
    return {held:base.hull.vertices(points) if len(held)<2 else points for held,points in result.items()}


def routes(clocks,by_time,items):
    """An effective route can coincide with another when only one direction appears."""
    sides = {items[j]["side"] for at in clocks for j in by_time[at]}
    assert sides and sides<={1,-1}
    yield {}
    yield {at:by_time[at] for at in clocks}
    if len(sides)==2:
        for side in (-1,1):
            yield {at:batch for at in clocks if (batch:=[j for j in by_time[at] if items[j]["side"]==side])}


def solve(items,paths,sizes,dates):
    """Use the same signed marks and margin relaxation as the common on/off envelope."""
    assert len(items)==len(paths)==len(sizes)
    by_time = defaultdict(list)
    for j,t in enumerate(items):
        assert len(paths[j])-1==len(sizes[j])==t["last"]-t["i"]>0
        by_time[t["i"]].append(j)
    stamps = sorted(by_time)
    assert all(dates[i]<=dates[j] for i,j in zip(stamps,stamps[1:]))
    final = max((t["last"] for t in items),default=0)
    after = dict(zip(stamps,stamps[1:]+[final+1]))
    states = {():{(c.CAPITAL,):None}}
    peak,width,relaxed,days,both = c.CAPITAL,1,0,0,0
    for _,group in groupby(stamps,key=dates.__getitem__):
        clocks = list(group)
        left,right = clocks[0],after[clocks[-1]]
        branches = []
        for batches in routes(clocks,by_time,items):
            # The first interval may have no eligible entry. Mark it anyway.
            points = states
            cuts = sorted({left,right,*batches})
            for a,z in zip(cuts,cuts[1:]):
                points,mark,count = base.block(points,items,paths,sizes,a,z,batches.get(a,()))
                peak = max(peak,mark)
                relaxed += count
            branches.append(points)
        states = merge(branches)
        width = max(width,sum(map(len,states.values())))
        both += len(branches)==4
        days += 1
    assert set(states)=={()}
    terminal = max(states[()])[0]
    assert c.CAPITAL<=terminal<=peak+1.e-5
    return dict(peak=peak,end=terminal,relaxations=relaxed,days=days,two_sided_dates=both,
                clocks=len(stamps),boundary_width=width)


def main(root):
    out = root/"okx26-mac-day-direction.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,_ = base.load()
    old = p.archive(SOURCE,DIGEST)
    assert old["hindsight_only"] and old["sources"][Path(base.__file__).name]==o.sha(Path(base.__file__))
    assert all(result[k]==old[k] for k in ("inputs","costs","risk","versions"))
    result.update(windows=chain.WINDOWS)
    result["inputs"].append(DIGEST)
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,base.__file__])})
    for name in chain.WINDOWS:
        book,ref,market,grid = start(name)
        record = {}
        for label,items in chain.cc.groups(book["tickets"]):
            paths = [base.hull.signed(t,market,grid) for t in items]
            sizes = [base.priority.exposure(t,market) for t in items]
            assert all(grid[t["i"]]==t["time"] for t in items)
            dates = {t["i"]:base.date_of(t["time"]) for t in items}
            row = solve(items,paths,sizes,dates)
            prior = old["periods"][name][label]
            assert all(row[k]==prior[k] for k in ("days","clocks"))
            assert all(row[k]>=prior[k]-1.e-5 for k in ("peak","end"))
            assert all(ref[label][k]==v for k,v in prior["mandatory"]["original"].items())
            record[label] = dict(row,prior=prior)
            print(name,label,round(row["peak"],2),round(row["end"],2),row["boundary_width"],row["relaxations"],flush=True)
        result["periods"][name] = record
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
