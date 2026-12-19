"""Necessary counts for any subset of the two-slot Mac book, never an entry rule.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_winner_budget <directory>
Use only archived native settlements and their existing five-minute valuations.
This hindsight calculation emits no portfolio of winners and no model features.
"""
from collections import defaultdict
from math import exp, log, log1p
from pathlib import Path
import sys

import numpy as np

from . import after_m1 as chain
from . import capital as c
from . import mac_relative_day as pool
from . import mac_strong_m4 as m
from . import observe as o

TARGET = 100000.
ROUND_UP = 1.e-8


def credits(items,paths):
    """Bound growth by positive terminal credits plus at most two open excesses.

    B is initial equity plus the full nonnegative terminal credit of every
    admission already made, sized at its true admission equity E. B never falls.
    At admission i at most one earlier order j is still live, so
    E_i <= B_i + E_j * max(mark_j(i) - credit_j, 0).
    If E_j <= D_j B_j, then E_i <= D_i B_i with D_i computed below.
    B thus grows by at most 1 + D_i * credit_i. A margin cut only reduces
    a positive contribution. At any earlier peak allow both live orders
    their best excess over the credited amounts at that same clock.
    """
    assert c.SLOTS==2 and len(items)==len(paths)
    live,rows = [],[]
    n = max((t["last"] for t in items),default=0)+1
    first,second = np.zeros(n),np.zeros(n)
    highest = 1.
    for t in sorted(items,key=lambda x:(x["i"],-x["score"],x["event"])):
        i,z,s,k = t["i"],t["last"],t["symbol"],t["event"]
        path = paths[k]
        assert i<z and len(path)==z-i+1 and np.isfinite(path).all() and min(path)>=0
        f = float(path[-1]) if t["net_r"]>0 else 0.
        live = [(v,a,b,u) for v,a,b,u in live if b>i]
        d = 1.+max((float(v[i-a]) for v,a,b,u in live if s!=u),default=0.)
        highest = max(highest,d)
        excess = d*np.maximum(0.,path[:-1]-f)
        live.append((excess,i,z,s))
        second[i:z] = np.maximum(second[i:z],np.minimum(first[i:z],excess))
        first[i:z] = np.maximum(first[i:z],excess)
        if f>0:
            rows.append((i,z,s,k,log1p(d*f)))
    return rows,log1p(float((first+second).max())),highest


def curves(rows,funded):
    """Maximum log credit per count, respecting occupancy and coin collisions.

    Row zero charges every positive settlement. Row one charges only those
    missing from the original funded list. A pair cannot admit another order,
    so defer its next update until the first release. Same-close exits precede
    admissions. No cashflows, prices or hypothetical fills are simulated here.
    """
    assert c.SLOTS==2
    starts,ends,due = defaultdict(list),defaultdict(list),defaultdict(list)
    for idx,(a,b,_,_,_) in enumerate(rows):
        assert a<b
        starts[a].append(idx)
        ends[b].append(idx)
    # Two tracks cannot contain more than twice a longest single-track schedule.
    last,width = -1,0
    for a,b,*_ in sorted(rows,key=lambda r:r[1]):
        if a>=last:
            last,width = b,width+1
    limit = min(len(rows),2*width)
    idle = np.zeros((2,limit+1))
    one = {}

    def add(source,gain,free):
        result = np.empty_like(source)
        result[:,0] = -np.inf
        np.add(source[:,:-1],gain,out=result[:,1:])
        if free:
            np.add(source[1],gain,out=result[1])
        return result

    for at in sorted(starts.keys()|ends.keys()):
        for rem,value in due.pop(at,()):
            dest = idle if rem is None else one[rem]
            np.maximum(dest,value,out=dest)
        for j in ends[at]:
            np.maximum(idle,one.pop(j),out=idle)
        for j in starts[at]:
            _,z,s,k,w = rows[j]
            for h,v in one.items():
                _,b,u,_,_ = rows[h]
                if u!=s:
                    rem = h if b>z else j if z>b else None
                    due[min(z,b)].append((rem,add(v,w,k in funded)))
            one[j] = add(idle,w,k in funded)
    assert not one and not due and np.all(np.diff(idle,axis=1)>=-1.e-10)
    assert np.all(idle[0]<=idle[1]+1.e-10) and abs(idle[0,-1]-idle[1,-1])<1.e-9
    return idle


def threshold(line,bonus):
    optimistic = line+bonus+ROUND_UP
    steps = int(np.searchsorted(optimistic,log(TARGET/c.CAPITAL),side="left"))
    before = None if steps==0 else c.CAPITAL*exp(optimistic[steps-1])
    assert before is None or before<TARGET
    return dict(minimum=steps if steps<len(line) else None,previous_ceiling=before,
                zero_ceiling=c.CAPITAL*exp(optimistic[0]),upper=c.CAPITAL*exp(optimistic[-1]))


def measure(items,paths,account):
    funded = {a["event"] for a in account["accepted"]}
    rows,bonus,highest = credits(items,paths)
    prior = sum(k in funded for _,_,_,k,_ in rows)
    assert account["win"]==prior and account["trades"]==len(funded)
    lines = curves(rows,funded)
    totals = {}
    for label,line in zip(("all","missed"),lines):
        totals[label] = dict(terminal=threshold(line,0.),peak=threshold(line,bonus),log_upper=line.tolist())
    assert account["end"]<=totals["missed"]["terminal"]["zero_ceiling"]
    assert account["highest"]<=totals["missed"]["peak"]["zero_ceiling"]
    return dict(funded_winners=prior,winners=len(rows),peak_factor=exp(bonus),admission_factor=highest,
                original={k:account[k] for k in ("end","highest","candidates","trades","win","max_dd",
                          "components","bound","stress")},counts=totals)


def main(root):
    out = root/"okx26-mac-winner-budget.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,_ = m.restore(pool.LEDGER)
    result.update(hindsight_only=True,target=TARGET,round_up=ROUND_UP)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,m.__file__,pool.__file__,
                              c.__file__,chain.__file__,chain.cc.__file__,chain.mk.__file__])})
    for name in chain.WINDOWS:
        book,ref,market,grid = start(name)
        record = {}
        for label,items in chain.cc.groups(book["tickets"]):
            paths = {t["event"]:chain.mk.fractions(t,market,grid) for t in items}
            record[label] = measure(items,paths,ref[label])
        result["periods"][name] = record
        d = record["all"]
        print(name,d["funded_winners"],d["winners"],round(d["peak_factor"],4),
              [(k,v["peak"]["minimum"],v["terminal"]["minimum"],round(v["peak"]["zero_ceiling"],2))
               for k,v in d["counts"].items()],flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
