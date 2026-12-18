"""Bound common-time marks using signed, immutable Nautilus receipts.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.chart_attainable <directory>

Diagnostic only, never an entry policy. A state stores banked cash and the
sizing base for each live ticket. Admission at standalone size is linear in
that state, as is retiring a ticket. A margin-limited size lies between zero
and standalone size. Both endpoints are covered: the skip branch has at
least as many available slots as holding a zero-size position. For any fixed
future subset, every future marked value is linear in the current state.
Thus the convex hull for a given live set suffices. No sign restriction on
marks, prior profits, or final receipts is needed. Even negative endpoint
states can be retained in the relaxation.

Only empty and singleton states can merge with two slots. Score ordering,
symbol conflicts and same-clock fees are preserved. The peak witness must
be replayed through the original allocator, with its actual margin constraint.
A verified hindsight maximum still contains future information.
"""
from collections import defaultdict
from pathlib import Path
import sys

import numpy as np

from . import capital as c
from . import chart_capacity as mk
from . import chart_leaders as lr
from . import chart_warning as w
from . import confirmation_capital as cc
from . import demand_ablation as d
from . import depth_capital as dc
from . import expanded as e
from . import observe as o
from . import opposing_cloud as fv
from . import peers as p
from . import radar_capital as cap
from . import recent_capital as uc
from . import reclaim as x


def vertices(table):
    """Monotone chain with exact orientation on the saved binary floats."""
    if len(table)<=2:
        return table
    points = sorted(table)
    if len(points[0])==1:
        return {k:table[k] for k in (points[0],points[-1])}
    assert len(points[0])==2
    ratios = {k:tuple(float(v).as_integer_ratio() for v in k) for k in points}
    scale = max(b for vals in ratios.values() for a,b in vals)
    exact = {k:tuple(a*(scale//b) for a,b in vals) for k,vals in ratios.items()}
    def chain(seq):
        stack = []
        for k in seq:
            u,v = exact[k]
            while len(stack)>=2:
                a,b = exact[stack[-2]]
                r,s = exact[stack[-1]]
                if (r-a)*(v-b)>(s-b)*(u-a):
                    break
                stack.pop()
            stack.append(k)
        return stack[:-1]
    return {k:table[k] for k in chain(points)+chain(reversed(points))}


def settle(states,tickets,paths,at):
    out = defaultdict(dict)
    changed = set()
    for held,points in states.items():
        keep = tuple(j for j in held if tickets[j]["last"]>at)
        if keep==held:
            out[keep].update(points)
            continue
        changed.add(keep)
        for vec,node in points.items():
            bank = vec[0]
            weights = []
            for j,weight in zip(held,vec[1:]):
                if j in keep:
                    weights.append(weight)
                else:
                    bank += weight*float(paths[j][-1])
            out[keep][(bank,*weights)] = node
    for k in changed:
        out[k] = vertices(out[k])
    return out


def chain(node):
    ids = []
    while node:
        node,j = node
        ids.append(j)
    return ids[::-1]


def solve(tickets,paths):
    """Maximize signed 5m marks, preserving admission and retirement order."""
    assert c.SLOTS==2 and len(tickets)==len(paths)
    order = sorted(range(len(tickets)),key=lambda j:(tickets[j]["i"],-tickets[j]["score"],tickets[j]["event"]))
    by_time = defaultdict(list)
    for j in order:
        t = tickets[j]
        assert t["i"]<t["last"] and t["last"]-t["i"]+1==len(paths[j])
        by_time[t["i"]].append(j)
    last = max((t["last"] for t in tickets),default=0)
    states = {():{(c.CAPITAL,):None}}
    peak,stamp,trace,width = c.CAPITAL,0,None,1
    clocks = list(by_time)
    for at,end in zip(clocks,clocks[1:]+[last+1]):
        states = settle(states,tickets,paths,at)
        active = set(by_time[at]).union(*(k for k in states))
        marks = {}
        for j in active:
            i = tickets[j]["i"]
            block = paths[j][at-i:end-i]
            if len(block)<end-at:
                block = np.pad(block,(0,end-at-len(block)),mode="edge")
            marks[j] = block
        for j in by_time[at]:
            pending = {}
            for held,points in states.items():
                if len(held)>=2 or (held and tickets[held[0]]["symbol"]==tickets[j]["symbol"]):
                    continue
                next_points = {}
                rate = float(marks[held[0]][0]) if held else 0.
                for vec,node in points.items():
                    equity = vec[0]+(vec[1]*rate if held else 0.)
                    next_points[(*vec,equity)] = (node,j)
                pending[(*held,j)] = next_points
            assert not pending.keys() & states.keys()
            states.update(pending)
        width = max(width,sum(map(len,states.values())))
        for held,points in states.items():
            if not held:
                continue
            values = np.asarray(list(points))
            equity = values[:,0,None]+values[:,1,None]*marks[held[0]]
            if len(held)==2:
                equity += values[:,2,None]*marks[held[1]]
            top = float(equity.max())
            if top>peak:
                i,k = divmod(int(equity.argmax()),end-at)
                peak,stamp,trace = top,at+k,list(points.values())[i]
    settled = settle(states,tickets,paths,last)
    assert set(settled)=={()}
    terminal, = max(settled[()])
    assert terminal<=peak+1e-6
    return dict(peak=peak,stamp=stamp,end=terminal,width=width,
                witness=chain(trace),terminal_witness=chain(settled[()][(terminal,)]))


def signed(t,market,grid):
    """Get standalone contributions from the unchanged 5m cash and marks."""
    sym,i,j = t["symbol"],t["i"],t["last"]
    span = slice(i,j+1)
    window = {sym:tuple(v[span] for v in market[sym])}
    value = c.allocate([e.align(t,-i)],window,grid[span],sample_at=slice(None))
    marks = value["sampled_equity"]/c.CAPITAL-1.
    assert marks[0]<=0 and np.isfinite(marks).all()
    size = min(c.RISK/t["risk"],c.CAP/t["price"])
    assert abs(value["accepted"][0]["units"]/c.CAPITAL-size)<size*1.e-10
    assert abs(marks[-1]-size*t["risk"]*t["net_r"])<1.e-10
    return marks


def verify(items,market,grid,alt,limit):
    paths = [signed(t,market,grid) for t in items]
    result = solve(items,paths)
    assert result["peak"]<=limit["peak"]+1e-5 and result["end"]<=limit["end"]+1e-5
    assert result["peak"]>=result["end"]-1e-5
    for field,key,objective in (("witness","highest","peak"),("terminal_witness","end","end")):
        chosen = [items[j] for j in result.pop(field)]
        book = fv.value(chosen,alt,market,grid)
        assert len(chosen)==book["trades"] and not book["skips"]
        assert abs(book[key]-result[objective])<1.e-5,(key,book[key],result[objective])
        if field=="witness":
            observed = c.allocate(chosen,market,grid,sample_at=[result["stamp"]])
            assert abs(observed["sampled_equity"][0]-result["peak"])<1.e-5
        result[field] = book
    result.update(previous=limit["peak"],candidates=len(items),clock=int(grid[result["stamp"]]))
    return result


def main(root):
    out = root/"okx26-chart-attainable.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,_,books,fees,rolling = d.load()
    reference = p.archive(lr.WARNING,lr.DIGEST)
    result["inputs"].append(lr.DIGEST)
    result["hindsight_only"] = True
    result["sources"] = {q.name:o.sha(q) for q in map(Path,[__file__,c.__file__,fv.__file__,mk.__file__])}
    for name in x.WINDOWS:
        book = books["15m"][name]
        market,grid = (uc.marks(book,rolling) if name=="recent" else
                       dc.market_for(name,book["instruments"],fees))
        alt = {cap.key(t):t for t in book["alternative"]}
        for label,items in cc.groups(w.eligible(book["tickets"])):
            old = reference["periods"][name][label]["union"]["ceiling"]
            assert len(items)==old["n"]
            r = verify(items,market,grid,alt,old)
            result["periods"].setdefault(name,{})[label] = r
            print(name,label,r["candidates"],r["width"],round(r["end"],2),round(r["peak"],2),
                  r["witness"]["trades"],round(r["witness"]["max_dd"]*100,2),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
