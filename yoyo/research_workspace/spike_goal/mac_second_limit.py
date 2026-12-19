"""Hindsight terminal envelope when only optional second admissions can be delayed.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_second_limit <directory>
Use existing signed marks. If both slots are free after exits, take the first
native plan. Otherwise either decline or take the next compatible candidate.
A pair cannot admit anything before its first release, so project its cash
and surviving basis directly to that release. With linear signed marks the
hull of (bank, surviving basis) retains all future terminal extrema. Check
available margin on each vertex. This is not a strategy or a peak estimate.
"""
from collections import defaultdict
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import chart_attainable as hull
from . import mac_priority_bound as rank
from . import observe as o


def order(t):
    return t["i"],-t["score"],t["event"]


def solve(items,paths,sizes):
    """Only terminal optimization. Skip forced-open mistakes only on the occupied branch."""
    assert c.SLOTS==2 and len(items)==len(paths)==len(sizes)
    starts,ends,due = defaultdict(list),defaultdict(list),defaultdict(lambda:defaultdict(dict))
    for j in sorted(range(len(items)),key=lambda k:order(items[k])):
        t = items[j]
        assert t["last"]-t["i"]==len(paths[j])-1==len(sizes[j])>0
        assert sizes[j][0]<=c.CAP+1.e-8
        starts[t["i"]].append(j)
        ends[t["last"]].append(j)
    one = {}
    idle = {(c.CAPITAL,):None}
    checked,width = 0,0
    terminal = [float(path[-1]) for path in paths]
    for at in sorted(starts.keys()|ends.keys()):
        for h in ends[at]:
            for (bank,basis),node in one.pop(h,{}).items():
                idle[(bank+basis*terminal[h],)] = node
        for h,points in due.pop(at,{}).items():
            if h is None:
                idle.update(points)
            else:
                assert items[h]["last"]>at
                one[h] = hull.vertices({**one.get(h,{}),**points})
        idle = hull.vertices(idle)
        for j in starts[at]:
            s,z = items[j]["symbol"],items[j]["last"]
            for h,points in one.items():
                if items[h]["symbol"]==s:
                    continue
                b = items[h]["last"]
                left = h if b>z else j if b<z else None
                dest = due[min(b,z)][left]
                age = at-items[h]["i"]
                mark,exposure = float(paths[h][age]),float(sizes[h][age])
                for (bank,basis),node in points.items():
                    now = bank+basis*mark
                    assert now>0 and basis*exposure<(3.-c.CAP)*now-1.e-8
                    checked += 1
                    if b<z:
                        vec = (bank+basis*terminal[h],now)
                    elif b>z:
                        vec = (bank+now*terminal[j],basis)
                    else:
                        vec = (bank+basis*terminal[h]+now*terminal[j],)
                    dest[vec] = (node,j)
            if idle:
                assert all(bank>0 for bank, in idle)
                one[j] = {(bank,bank):(node,j) for (bank,),node in idle.items()}
                idle = {}
        width = max(width,sum(map(len,one.values())))
    assert not one and not due
    end, = max(idle)
    return dict(end=end,checked=checked,width=width),hull.chain(idle[(end,)])


def verify(items,chosen):
    """Independent replay of the mandatory first-slot decisions on one ordered witness."""
    held = {}
    used = set(chosen)
    assert len(used)==len(chosen)
    counts = [0,0]
    for j in sorted(range(len(items)),key=lambda k:order(items[k])):
        t = items[j]
        held = {s:z for s,z in held.items() if z>t["i"]}
        if j in used:
            assert t["symbol"] not in held and len(held)<2
            counts[len(held)] += 1
            held[t["symbol"]] = t["last"]
        else:
            assert held
    assert sum(counts)==len(chosen)
    return dict(flat=counts[0],second=counts[1])


def evaluate(items,market,grid,ref,alt):
    paths = [hull.signed(t,market,grid) for t in items]
    sizes = [rank.exposure(t,market) for t in items]
    record,chosen = solve(items,paths,sizes)
    record.update(verify(items,chosen))
    original = {v["event"] for v in ref["accepted"]}
    actual = verify(items,[j for j,t in enumerate(items) if t["event"] in original])
    paid = chain.fv.value([items[j] for j in chosen],alt,market,grid)
    assert not paid["skips"] and paid["trades"]==len(chosen)
    assert abs(paid["end"]-record["end"])<1.e-5
    assert ref["end"]<=record["end"]+1.e-5<=ref["bound"]["end"]+2.e-5
    keys = ("trades","win","end","highest","max_dd","components","stress")
    record.update(path={k:paid[k] for k in keys},candidates=len(items),
                  original=dict(actual,**{k:ref[k] for k in keys}))
    return record


def main(root):
    out = root/"okx26-mac-second-limit.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening,_ = rank.m.restore(rank.pool.LEDGER)
    result.update(hindsight_only=True,windows=chain.WINDOWS)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,hull.__file__,rank.__file__,
        rank.m.__file__,rank.pool.__file__,chain.__file__,chain.cc.__file__,chain.fv.__file__,c.__file__])})
    for name in chain.WINDOWS:
        book,ref,market,grid = opening(name)
        alt = {chain.cap.key(t):t for t in book["alternative"]}
        record = {}
        for label,items in chain.cc.groups(book["tickets"]):
            row = evaluate(items,market,grid,ref[label],alt)
            record[label] = row
            print(name,label,len(items),row["flat"],row["second"],round(row["end"],2),flush=True)
        result["periods"][name] = record
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
