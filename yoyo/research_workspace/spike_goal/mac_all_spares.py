"""Bound optional non-payer access without losing any daily-watch paid trade.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_all_spares <directory>
Offline terminal diagnostic on signed native receipts. Never export selections
or use their outcomes to size, time or authorize a new trade. No DD filter.
"""
from math import prod
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_preserve_watch as frozen
from . import mac_watch_midpoint as source
from . import observe as o
from . import peers as p

policy,early,exact = source.policy,source.early,frozen.exact
SOURCE = p.ROOT/"exp-spike-mac-preserve-watch-okx26-20261219-v1"/"okx26-mac-preserve-watch.json.gz"
SHA = "9255a2a5bd29f17e5f0526e68c6988ed6f044a0f82f8b9abab7d4894ea515498"
TARGET = 100000.


def necessary(factors,target=TARGET):
    """The best k permitted blocks are those with the largest multiplicative gains."""
    assert factors and all(0<a<=b+1.e-8 for a,b in factors)
    ratios = sorted([max(1.,b/a) for a,b in factors],reverse=True)
    initial = c.CAPITAL*prod(a for a,_ in factors)
    curve = [initial*prod(ratios[:k]) for k in range(len(ratios)+1)]
    return dict(maxima=curve,minimum=next((k for k,x in enumerate(curve) if x>target),None))


def optimize(rows,paths,must):
    required = {j for j,t in enumerate(rows) if t["event"] in must}
    if not rows:
        return 1.,[]
    signed,sizes = zip(*(paths[t["event"]] for t in rows))
    best,ids,_ = exact.solve(rows,signed,sizes,required)
    assert required<=set(ids)
    return best/c.CAPITAL,[rows[j] for j in ids]


def measure(items,payer,record,market,grid,actual):
    must = {t["event"] for t in record["accepted"]}
    fixed = [t for t in items if t["event"] in must]
    assert len(must)==len(fixed)==record["trades"] and must<=payer
    baseline = c.allocate(fixed,market,grid)
    assert not baseline["skips"] and baseline["accepted"]==record["accepted"]
    exact.cost.check(baseline["end"],record["end"])
    paths = {t["event"]:(exact.limit.hull.signed(t,market,grid),exact.limit.rank.exposure(t,market))
             for t in items}
    assert len(paths)==len(items)
    segments = early.access.blocks(items) if actual else [(None,items)]
    chosen = {"payer":[],"full":[]}
    factors = []
    for _,block in segments:
        eligible = [t for t in block if t["event"] in payer]
        a,small = optimize(eligible,paths,must)
        b,large = optimize(block,paths,must)
        factors.append((a,b))
        chosen["payer"].extend(small)
        chosen["full"].extend(large)
    result = dict(required=len(must),original=baseline["end"],plans=len(items),payer_plans=len(paths.keys()&payer))
    for j,(arm,selected) in enumerate(chosen.items()):
        account = c.allocate(selected,market,grid)
        assert not account["skips"] and len(selected)==account["trades"]
        assert must<={r["event"] for r in account["accepted"]}
        exact.cost.check(account["end"],c.CAPITAL*prod(v[j] for v in factors))
        new = [r for r in account["accepted"] if r["event"] not in must]
        result[arm] = dict(extra=len(new),extra_wins=sum(r["net"]>0 for r in new),
                           outside=sum(r["event"] not in payer for r in new),
                           **{k:account[k] for k in ("end","win","trades","max_dd","components")})
    assert result["full"]["end"]+1.e-5>=result["payer"]["end"]>=baseline["end"]-1.e-5
    if actual:
        curve = necessary(factors)
        exact.cost.check(curve["maxima"][0],result["payer"]["end"])
        exact.cost.check(curve["maxima"][-1],result["full"]["end"])
        result["access"] = curve
    return result


def evaluate(name,book,broad,market,grid,ref,paid,old=None):
    core = policy.shadow.labels(book,ref["proof"])
    small = source.pc.subset(book,core)
    links = exact.reserve.match.links(small,broad)
    mapping = links["mapping"]
    assert not links["absent"] and set(mapping.values())<=paid
    base,pool = [dict(chain.cc.groups(b["tickets"])) for b in (small,broad)]
    groups = {}
    for k,rows in pool.items():
        joint,_ = frozen.align(base[k],rows,mapping) if k=="all" else exact.combine(base[k],rows,set(mapping.values()))
        groups[k] = joint
    early.paired(groups)
    keys = set(mapping.values())
    payer = set(core)
    for t in pool["all"]:
        k = t["event"]
        if k in paid and k not in keys:
            payer.add(k+"#supplement" if k in core else k)
    assert len(payer)==len(paid) and payer<={t["event"] for t in groups["all"]}
    output = {}
    for k,items in groups.items():
        row = measure(items,payer,ref["accounts"][k],market,grid,k in ("all","matched"))
        if old is not None:
            previous = old["accounts"][k]
            assert previous["plans"]==row["payer_plans"] and previous["required"]==row["required"]
            exact.cost.check(previous["fixed"]["terminal"],row["payer"]["end"])
        output[k] = row
    a = output["all"]
    print(name,a["plans"],a["required"],round(a["payer"]["end"],2),a["access"]["minimum"],
          [round(t["full"]["end"],2) for t in output.values()],flush=True)
    return output


def main(root):
    out = root/"okx26-mac-all-spares.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(SOURCE,SHA)
    assert all(old["sources"][f.name]==o.sha(f) for f in map(Path,[frozen.__file__,exact.__file__,c.__file__]))
    engine,broad,market,grid,rates,ref = early.load()
    _,(book,_,other,_,_) = source.earlier()
    assert (grid==other).all()
    paid = early.payment(broad,market,grid,rates,ref)
    name = early.rec.NAME
    periods = {name:evaluate(name,book,broad,market,grid,ref,paid)}
    result,start = policy.weeks.watch.prior.baseline()
    original = p.archive(frozen.SOURCE,frozen.SHA)
    daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    gates = p.archive(policy.shadow.SOURCE,policy.shadow.SHA)
    for doc in (engine,original,daily,gates,old):
        assert all(result[k]==doc[k] for k in ("versions","risk","costs"))
    for name in chain.WINDOWS:
        base,_,broad,market,grid = start(name)
        book = policy.weeks.recover(base,broad,daily["periods"][name]["added"])
        paid = policy.shadow.labels(broad,gates["periods"][name]["full"]["proof"])
        periods[name] = evaluate(name,book,broad,market,grid,original["periods"][name],paid,old["periods"][name])
    result.update(windows=source.WINDOWS,periods=periods,hindsight_only=True,target=TARGET)
    result["inputs"].extend([SHA,early.SHA,early.VERIFIED,source.audit.CONTEXT,frozen.SHA,
                             policy.weeks.SHA,policy.shadow.SHA])
    files = [__file__,frozen.__file__,exact.__file__,source.__file__,early.__file__,early.access.__file__,
             policy.__file__,policy.weeks.__file__,policy.shadow.__file__,exact.limit.hull.__file__,
             exact.limit.rank.__file__,exact.reserve.match.__file__,chain.__file__,c.__file__]
    result["sources"].update({v.name:o.sha(v) for v in map(Path,files)})
    with out.open("xb") as f:
        f.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
