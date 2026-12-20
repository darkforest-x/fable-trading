"""Count necessary calendar reservation releases, not a trading decision.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_virtual_budget <directory>
Keep the paid book, relax filters for any supplementary six-clock or H8
contract, and count each removed or monetized virtual interval once.
Native signed valuations and the two-slot mandatory optimizer are unchanged.
"""
from itertools import combinations
from pathlib import Path
import sys
import tempfile

import numpy as np

from . import mac_supplement_access as pool

rule,month,policy = pool.rule,pool.month,pool.policy
history,frozen = rule.archive,rule.frozen
chain,c,o,p = pool.chain,pool.c,pool.o,pool.p
check = frozen.exact.cost.check
TARGET = frozen.extra.TARGET
SOURCE = p.ROOT/"exp-spike-mac-clock-release-okx26-20261219-v1"/"okx26-mac-clock-release.json.gz"
SHA = "ba4a8862cd2f9cfc2c5c86c556b8aeb057bfac1d2bf14f02c8ddee754c94619e"


def components(items):
    """Split where all feasible intervals have expired, including same-close releases."""
    block,end = [],-1
    for row in sorted(items,key=lambda t:(t["i"],t["event"])):
        assert row["i"]<row["last"]
        if block and row["i"]>=end:
            yield block
            block = []
        block.append(row)
        end = max(end,row["last"])
    if block:
        yield block


def alternatives(block,paid,virtual,paths,zeros):
    """Solve every local mandatory subset. A free virtual may also be funded."""
    ids = {t["event"] for t in block}
    held = sorted(virtual&ids)
    assert not paid&virtual and len(ids)==len(block)
    original = {k:paths[k] for k in ids}
    choices = []
    for n in range(len(held)+1):
        best = None
        for kept in combinations(held,len(held)-n):
            shadow = frozenset(kept)
            required = (paid&ids)|shadow
            selectable = frozen.compatible(block,required)
            marks = {**original,**{k:zeros[k] for k in kept}}
            gain,rows = frozen.extra.optimize(selectable,marks,required)
            if best is None or gain>best[0]:
                best = (gain,rows,shadow)
        assert best[0]>0 and (not choices or best[0]+1.e-8>=choices[-1][0])
        choices.append(best)
    # Prior components compound only settled gains. Give the current component
    # free removal of every hold and loss for a separate sampled-peak ceiling.
    positive = {k:np.maximum(0.,v[0])+1.e-12 for k,v in original.items()}
    upper = chain.mk.compute(block,positive)["peak"]/c.CAPITAL
    assert upper+1.e-8>=choices[-1][0]
    return choices,upper


def combine(parts):
    """Max-product convolution across flat intervals, indexed by total releases."""
    states = [(c.CAPITAL,())]
    count = sum(len(options)-1 for options,_ in parts)
    peaks = [c.CAPITAL]*(count+1)
    for options,upper in parts:
        for k in range(count+1):
            peaks[k] = max(peaks[k],states[min(k,len(states)-1)][0]*upper)
        new = [None]*(len(states)+len(options)-1)
        for i,(balance,prior) in enumerate(states):
            for j,option in enumerate(options):
                value = balance*option[0]
                if new[i+j] is None or new[i+j][0]<value:
                    new[i+j] = (value,prior+(j,))
        states = new
    assert len(states)==len(peaks)
    assert all(a[0]<=b[0]+1.e-5 for a,b in zip(states,states[1:]))
    assert all(v[0]<=b+1.e-5 for v,b in zip(states,peaks))
    return states,peaks


def threshold(values):
    assert all(abs(v-TARGET)>1.e-5 for v in values)
    return next((k for k,v in enumerate(values) if v>TARGET),None)


def verify(rows,shadow,paid,market,grid,seat,expected):
    ids = {t["event"] for t in rows}
    assert len(ids)==len(rows) and shadow<=ids and paid<=ids-shadow
    admitted,financed = policy.shadow.reserve(rows,ids-shadow,grid,seat)
    assert admitted==ids
    account = c.allocate(financed,market,grid,sample_at=slice(None))
    assert not account["skips"] and account["trades"]==len(ids-shadow)
    check(account["end"],expected)
    summary = {k:account[k] for k in ("end","trades","win","max_dd","components")}
    return dict(summary,highest=float(account["sampled_equity"].max()))


def measure(items,record,old,market,grid,seat,real):
    paid = {t["event"] for t in record["accepted"]}
    virtual = set(record["virtual"])
    assert not paid&virtual and len(paid)==record["trades"] and len(virtual)==len(record["virtual"])
    allowed = frozen.compatible(items,paid)
    names = {t["event"] for t in allowed}
    assert paid|virtual<=names and len(names)==len(allowed)
    fixed = c.allocate([t for t in allowed if t["event"] in paid],market,grid)
    assert fixed["accepted"]==record["accepted"] and not fixed["skips"]
    check(fixed["end"],record["end"])
    result = dict(total=len(items),compatible=len(allowed),paid=len(paid),virtual=len(virtual),
                  baseline=rule.prior.summary(record))
    ends = []
    for held,field in ((virtual,"original"),(set(),"paid_only")):
        selected,bound = frozen.envelope(allowed,paid|held,held,market,grid,real)
        check(bound["fixed"],record["end"])
        assert bound["terminal"]>=old[field]["terminal"]-1.e-5
        witness = verify(selected,held,paid,market,grid,seat,bound["terminal"])
        ends.append(witness["end"])
    assert ends[0]<=ends[1]+1.e-5
    result.update(locked=ends[0],unlocked=ends[1])
    if not real:
        return result
    paths = {t["event"]:frozen.contribution(t,set(),market,grid) for t in allowed}
    zeros = {t["event"]:frozen.contribution(t,virtual,market,grid)
             for t in allowed if t["event"] in virtual}
    parts = [alternatives(block,paid,virtual,paths,zeros) for block in components(allowed)]
    states,peaks = combine(parts)
    curve = [v[0] for v in states]
    assert len(curve)==len(virtual)+1
    check(curve[0],ends[0])
    check(curve[-1],ends[-1])
    n = threshold(curve)
    witnesses = {}
    for k in sorted({0,len(virtual)}|({n,max(0,n-1)} if n is not None else set())):
        choice = [options[j] for (options,_),j in zip(parts,states[k][1])]
        chosen = [t for _,rows,_ in choice for t in rows]
        shadow = frozenset().union(*(s for _,_,s in choice))
        assert len(virtual-shadow)==k
        audit = verify(chosen,shadow,paid,market,grid,seat,curve[k])
        assert audit["highest"]<=peaks[k]+1.e-5
        witnesses[str(k)] = audit
    return dict(result,terminal=curve,minimum=n,peak_upper=peaks,peak_minimum=threshold(peaks),
                witnesses=witnesses,components=len(parts),local_subsets=sum(2**(len(v)-1) for v,_ in parts))


def evaluate(inputs,daily,ref,closed,timing,archived,old,monthly,obs,seat):
    raw,_,broad,market,grid = inputs
    base = policy.weeks.recover(raw,broad,daily["added"])
    _,before,_,_ = rule.replay(base,ref["proof"],closed,market,grid,obs,seat)
    for k,record in before.items():
        assert rule.prior.summary(record)==archived[k]["baseline"]
        assert len(record["virtual"])==archived[k]["virtual"]
        if timing:
            assert all(record[f]==timing["accounts"][k][f] for f in ("accepted","virtual"))
    month.eight.half.pool.verify_marks(monthly,market,grid)
    source,_ = rule.source.audit.append(base,monthly,set(pool.contracts(monthly)),month.eight.PREFIX)
    full,_ = rule.source.audit.append(source,broad,set(pool.contracts(broad)),"Outside/")
    assert set(pool.contracts(full).values())==set(pool.contracts(broad).values())|set(pool.contracts(monthly).values())
    groups = dict(chain.cc.groups(full["tickets"]))
    rule.source.early.paired(groups)
    result = {}
    for k,items in groups.items():
        real = k in ("all","matched")
        six = [t for t in items if not t["event"].startswith(month.eight.PREFIX)]
        assert len(six)==archived[k]["plans"]
        assert old[k]["original"]==archived[k]["diagnostic"]
        required = {r["event"] for r in before[k]["accepted"]}
        for held,field in ((set(before[k]["virtual"]),"original"),(set(),"paid_only")):
            _,bound = frozen.envelope(six,required|held,held,market,grid,real)
            check(bound["terminal"],old[k][field]["terminal"])
        result[k] = measure(items,before[k],old[k],market,grid,seat,real)
    return result


def main(root):
    out = root/"okx26-mac-virtual-budget.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = policy.weeks.watch.prior.baseline()
    original = p.archive(history.SOURCE,history.SHA)
    release = p.archive(SOURCE,SHA)
    fixed = p.archive(rule.clock.SOURCE,rule.clock.SHA)
    daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    base = p.archive(frozen.extra.frozen.SOURCE,frozen.extra.frozen.SHA)
    timing = p.archive(frozen.pins.SOURCE,frozen.pins.SHA)
    monthly = p.archive(month.SOURCE,month.SHA)
    for doc in (original,release,fixed,daily,base,timing,monthly):
        assert all(result[k]==doc[k] for k in ("versions","costs","risk"))
    for src in map(Path,[history.__file__,frozen.__file__,frozen.exact.__file__,frozen.extra.__file__,
                         policy.shadow.seat.RULE,rule.clock.RULE,c.__file__]):
        assert release["sources"][src.name]==o.sha(src)
    closed = {k:(end,fixed["periods"][k]["contributions"]) for k,(_,end) in rule.source.WINDOWS.items()
              if k!="recent"}
    result.update(windows=chain.WINDOWS,hindsight_only=True,target=TARGET,sources=dict(release["sources"]),
                  inputs=[*release["inputs"],SHA,month.SHA])
    files = [__file__,rule.__file__,pool.__file__,month.__file__,month.eight.half.pool.__file__,
             rule.source.audit.__file__,rule.source.audit.rec.half.add.__file__,chain.cc.__file__]
    result["sources"].update({v.name:o.sha(v) for v in map(Path,files)})
    with tempfile.TemporaryDirectory() as tmp:
        obs,seat = rule.clock.build(Path(tmp)),policy.shadow.seat.build(Path(tmp))
        for name in chain.WINDOWS:
            row = evaluate(start(name),daily["periods"][name],base["periods"][name],closed,
                           timing["periods"].get(name),original["periods"][name],release["periods"][name],
                           monthly["monthly"][name],obs,seat)
            result["periods"][name] = row
            a = row["all"]
            print(name,a["components"],a["local_subsets"],round(a["locked"],2),
                  round(a["unlocked"],2),a["minimum"],a["peak_minimum"],flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
