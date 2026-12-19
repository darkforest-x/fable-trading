"""Terminal hindsight bound when every funded core trade must survive.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_preserve_core <directory>
Only optional non-core additions can be skipped. This is an offline question,
never an executable filter. Use signed marks from archived Nautilus fills.
"""
from collections import defaultdict
from math import fsum
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_native_traps_capital as prior
from . import mac_reserve_core as reserve
from . import mac_runner_cost as cost
from . import mac_second_limit as limit
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-reserve-core-okx26-20261219-v1"/"okx26-mac-reserve-core.json.gz"
DIGEST = "9b1eb744456c15aabac511ab12c94ee48c9cffe80f697db03f752f51ef7d42fb"


def solve(items,paths,sizes,must):
    """Propagate signed bank/basis vertices, retaining only mandatory-compatible paths.

    At a required offer every unreleased pair is incompatible, including a
    pair opened earlier in the same batch. Discard those deferred states
    before generating new pairs. Discard idle and single skips afterwards.
    Releases at this timestamp have already entered the surviving hulls.
    Full exposure and positive equity checks are linear on each live hull.
    """
    assert c.SLOTS==2 and len(items)==len(paths)==len(sizes) and must<=set(range(len(items)))
    starts,ends = defaultdict(list),defaultdict(list)
    for j in sorted(range(len(items)),key=lambda k:limit.order(items[k])):
        a,b = items[j]["i"],items[j]["last"]
        assert b-a==len(paths[j])-1==len(sizes[j])>0 and sizes[j][0]<=c.CAP+1e-8
        starts[a].append(j)
        ends[b].append(j)
    idle,one = {(c.CAPITAL,):None},{}
    due = defaultdict(lambda:defaultdict(dict))
    final = [float(v[-1]) for v in paths]
    checked = 0
    for at in sorted(starts.keys()|ends.keys()):
        for h in ends[at]:
            for (bank,basis),node in one.pop(h,{}).items():
                idle[(bank+basis*final[h],)] = node
        for h,points in due.pop(at,{}).items():
            if h is None:
                idle.update(points)
            else:
                assert items[h]["last"]>at
                one[h] = limit.hull.vertices({**one.get(h,{}),**points})
        idle = limit.hull.vertices(idle)
        for j in starts[at]:
            if j in must:
                due.clear()
            t = items[j]
            z = t["last"]
            for h,points in one.items():
                u = items[h]
                if u["symbol"]==t["symbol"]:
                    continue
                b,age = u["last"],at-u["i"]
                dest = due[min(z,b)][h if b>z else j if z>b else None]
                mark,exposure = float(paths[h][age]),float(sizes[h][age])
                for (bank,basis),node in points.items():
                    equity = bank+basis*mark
                    assert equity>0 and basis*exposure<(3.-c.CAP)*equity-1e-8
                    checked += 1
                    if z<b:
                        key = (bank+equity*final[j],basis)
                    elif b<z:
                        key = (bank+basis*final[h],equity)
                    else:
                        key = (bank+basis*final[h]+equity*final[j],)
                    dest[key] = (node,j)
            assert all(bank>0 for bank, in idle)
            opened = {(bank,bank):(node,j) for (bank,),node in idle.items()}
            if j in must:
                one.clear()
                idle.clear()
            if opened:
                one[j] = opened
    if not idle:
        raise ValueError("Incompatible mandatory trades")
    assert not one and not due
    end, = max(idle)
    ids = limit.hull.chain(idle[(end,)])
    assert must<=set(ids) and len(ids)==len(set(ids))
    return end,ids,checked


def roles(items,account):
    """Reconcile reserved-slot losses separately from displaced funding."""
    rows = cost.audit(items,account)["rows"]
    out = {}
    for role in ("core","outside"):
        group = [r for r in rows if account["status"][r["event"]]==role]
        components = {k:fsum(r[leg][k] for r in group for leg in ("first","second"))
                      for k in cost.FIELDS}
        cost.check(components["net"],account["breakdown"][role]["net"])
        out[role] = dict(n=len(group),**components)
    return out


def combine(frozen,items,keys):
    """Cross-source display IDs may repeat even though quote contracts differ.

    Keep original economic order. Only disambiguate an optional namesake.
    The same symbol cannot take both simultaneous quotes in any event.
    """
    fixed = {t["event"]:t for t in frozen}
    assert len(fixed)==len(frozen)
    joint = list(frozen)
    collisions = 0
    for t in items:
        k = t["event"]
        if k in keys:
            continue
        if k in fixed:
            assert t["symbol"]==fixed[k]["symbol"]
            if not t["draw"]:
                assert chain.cc.contract(t)!=chain.cc.contract(fixed[k])
            t = dict(t,event=k+"#supplement")
            collisions += 1
        joint.append(t)
    assert len({t["event"] for t in joint})==len(joint)
    assert sorted(range(len(joint)),key=lambda j:limit.order(joint[j]))==sorted(
        range(len(joint)),key=lambda j:(joint[j]["i"],-joint[j]["score"],joint[j]["event"].removesuffix("#supplement")))
    return joint,collisions


def evaluate(core,base,items,record,keys,market,grid):
    kept = {r["event"] for r in base["accepted"]}
    frozen = [t for t in core if t["event"] in kept]
    assert len(frozen)==len(kept)
    original = c.allocate(frozen,market,grid)
    assert not original["skips"] and original["accepted"]==base["accepted"]
    cost.check(original["end"],base["end"])
    joint,collisions = combine(frozen,items,keys)
    must = set(range(len(frozen)))
    paths = [limit.hull.signed(t,market,grid) for t in joint]
    sizes = [limit.rank.exposure(t,market) for t in joint]
    end,ids,checked = solve(joint,paths,sizes,must)
    paid = c.allocate([joint[j] for j in ids],market,grid)
    assert not paid["skips"] and len(ids)==paid["trades"] and end>=base["end"]-1e-6
    assert kept<={r["event"] for r in paid["accepted"]}
    cost.check(end,paid["end"])
    return dict(original=base["end"],required=len(kept),optional=len(joint)-len(kept),collisions=collisions,
                checked=checked,terminal=end,reserved=roles(items,record),
                witness={k:paid[k] for k in ("trades","win","max_dd","components","end")})


def main(root):
    out = root/"okx26-mac-preserve-core.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = prior.baseline()
    old = p.archive(SOURCE,DIGEST)
    assert old["inputs"][:-1]==result["inputs"]
    assert all(old[k]==result[k] for k in ("versions","costs","risk"))
    assert {k:tuple(v) for k,v in old["windows"].items()}==chain.WINDOWS
    assert old["sources"]["mac_reserve_core.py"]==o.sha(Path(reserve.__file__))
    result["inputs"].append(DIGEST)
    result.update(hindsight_only=True)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,reserve.__file__,prior.__file__,
        cost.__file__,limit.__file__,limit.rank.__file__,limit.hull.__file__,reserve.match.__file__])})
    for name in chain.WINDOWS:
        base,original,broad,market,grid = start(name)
        before = old["periods"][name]
        meta = reserve.match.links(base,broad)
        assert not meta["absent"] and meta["mapping"]==before["mapping"]
        keys = set(meta["mapping"].values())
        core = dict(chain.cc.groups(base["tickets"]))
        accounts = {}
        for label,items in chain.cc.groups(broad["tickets"]):
            a = evaluate(core[label],original[label],items,before["accounts"][label],keys,market,grid)
            accounts[label] = a
        result["periods"][name] = accounts
        print(name,[round(v["terminal"],2) for v in accounts.values()],flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
