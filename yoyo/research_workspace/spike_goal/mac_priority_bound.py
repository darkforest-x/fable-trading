"""Upper bound for ranking simultaneous entries without withholding free slots.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_priority_bound <directory>
This diagnostic considers even rankings chosen with future knowledge. Original
Nautilus legs, same-bar ordering, sizing and costs are immutable. Only aggregate
upper bounds are returned. This is not an executable priority policy.
"""
from collections import defaultdict
from pathlib import Path
import sys

import numpy as np

from . import after_m1 as chain
from . import capital as c
from . import chart_attainable as hull
from . import mac_relative_day as pool
from . import mac_strong_m4 as m
from . import observe as o


def choices(tickets,held,batch):
    """All ordered maximal admissions at the current clock, with coin exclusion."""
    if len(held)==c.SLOTS:
        yield ()
        return
    available = [j for j in batch if all(tickets[j]["symbol"]!=tickets[h]["symbol"] for h in held)]
    if not available:
        yield ()
    for j in available:
        for rest in choices(tickets,(*held,j),available):
            yield (j,*rest)


def force(states,tickets,batch,marks,exposure):
    """Map each reachable hull to every mandatory fill sequence.

    With a single earlier position, required margin is linear in bank and
    admission basis. If every vertex can pay full size, so can the entire
    hull. Otherwise relax that state's next fill to either endpoint, and
    also permit no admission in case remaining margin is zero. There is no
    second new order after such a fill. Starting flat, two entries always
    fit by the verified cost and exposure caps. A nonpositive account
    cannot meet the drawdown requirement.
    """
    assert c.SLOTS==2 and c.CAP<=.75
    result = defaultdict(dict)
    relaxed = 0
    for held,points in states.items():
        for seq in choices(tickets,held,batch):
            if not seq:
                result[held].update(points)
                continue
            relax = False
            if held:
                h, = held
                relax = any(base*exposure[h]>(3-c.CAP)*(bank+base*marks[h][0])-1.e-8
                            for bank,base in points)
            if relax:
                relaxed += 1
                result[held].update(points)
            dest = result[held+seq]
            for vec in points:
                now = vec[0]+sum(v*marks[h][0] for h,v in zip(held,vec[1:]))
                if relax:
                    dest[(*vec,0.)] = None
                added = []
                for j in seq:
                    assert -.01<marks[j][0]<=0 and exposure[j]<=c.CAP+1.e-9
                    added.append(float(now))
                    now *= 1.+marks[j][0]
                dest[(*vec,*added)] = None
    return result,relaxed


def solve(tickets,paths,notional):
    """Linear signed five-minute marks. Only flat and singleton hulls can merge."""
    by_time = defaultdict(list)
    for j,t in enumerate(tickets):
        assert t["last"]>t["i"] and len(paths[j])==t["last"]-t["i"]+1
        assert len(notional[j])==len(paths[j])-1
        by_time[t["i"]].append(j)
    stamps = sorted(by_time)
    end = max((t["last"] for t in tickets),default=0)
    states = {():{(c.CAPITAL,):None}}
    peak,width,relaxed = c.CAPITAL,1,0
    for a,z in zip(stamps,stamps[1:]+[end+1]):
        states = hull.settle(states,tickets,paths,a)
        active = set(by_time[a]).union(*states)
        marks,exposure = {},{}
        for j in active:
            i = a-tickets[j]["i"]
            seq = paths[j][i:i+z-a]
            if len(seq)<z-a:
                seq = np.pad(seq,(0,z-a-len(seq)),mode="edge")
            marks[j] = seq
            exposure[j] = notional[j][i]
        states,count = force(states,tickets,by_time[a],marks,exposure)
        relaxed += count
        width = max(width,sum(map(len,states.values())))
        for held,points in states.items():
            values = np.asarray(list(points))
            equity = values[:,0,None]+values[:,1,None]*marks[held[0]]
            if len(held)==2:
                equity += values[:,2,None]*marks[held[1]]
            peak = max(peak,float(equity.max()))
    flat = hull.settle(states,tickets,paths,end)
    assert set(flat)=={()}
    final = max(flat[()])[0]
    assert final<=peak+1.e-6
    return dict(peak=peak,end=final,relaxations=relaxed,states=width,clocks=len(stamps),
                simultaneous=sum(len(batch)>1 for batch in by_time.values()))


def exposure(t,market):
    """Actual active leg counts per unit of standalone admission equity."""
    i,z = t["i"],t["last"]
    price = market[t["symbol"]][0][i:z]
    units = min(c.RISK/t["risk"],c.CAP/t["price"])
    legs = np.zeros(z-i)
    for leg in t["legs"]:
        legs[:leg["j"]-i] += .5
    return price*units*legs


def main(root):
    out = root/"okx26-mac-priority-bound.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,_ = m.restore(pool.LEDGER)
    result["hindsight_only"] = True
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,m.__file__,pool.__file__,
                           c.__file__,chain.__file__,chain.cc.__file__,hull.__file__,hull.e.__file__])})
    for name in chain.WINDOWS:
        book,ref,market,grid = start(name)
        record = {}
        for label,items in chain.cc.groups(book["tickets"]):
            paths = [hull.signed(t,market,grid) for t in items]
            sizes = [exposure(t,market) for t in items]
            value = solve(items,paths,sizes)
            old = ref[label]
            assert not any(why=="insolvent" for _,why in old["skips"])
            assert old["highest"]<=value["peak"]+1.e-5 and old["end"]<=value["end"]+1.e-5
            record[label] = dict(value,original={k:old[k] for k in ("end","highest","candidates","trades",
                                    "win","max_dd","components","bound","stress")})
        result["periods"][name] = record
        print(name,[(k,round(v["end"],2),round(v["peak"],2),v["relaxations"])
                    for k,v in record.items()],flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
