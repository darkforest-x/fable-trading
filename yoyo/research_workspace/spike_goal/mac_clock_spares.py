"""Six-clock terminal and marked ceilings with fixed calendar reservations.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_clock_spares <directory>
Optimistic diagnostic only. A virtual reservation has a real lifetime and
symbol but zero cash, margin and marked exposure. Never emit oracle orders.
"""
from collections import defaultdict
from math import prod
from pathlib import Path
import sys
import tempfile

import numpy as np

from . import after_m1 as chain
from . import capital as c
from . import mac_all_spares as extra
from . import mac_coin_miss as pins
from . import observe as o
from . import peers as p

clock, policy, source = pins.clock, pins.policy, pins.source
exact = extra.exact


def compatible(items,required):
    """Eliminate only intervals conflicting with a mandatory slot in [entry, release)."""
    changes = defaultdict(list)
    by_symbol = defaultdict(list)
    for t in items:
        if t["event"] in required:
            a,b = t["i"],t["last"]
            assert a<b
            changes[a].append(1)
            changes[b].append(-1)
            by_symbol[t["symbol"]].append((a,b))
    assert sum(map(len,by_symbol.values()))==len(required)
    double = []
    active = 0
    for at in sorted(changes):
        if active==c.SLOTS:
            double.append((previous,at))
        active += sum(changes[at])
        assert 0<=active<=c.SLOTS
        previous = at
    assert active==0
    for intervals in by_symbol.values():
        pairs = sorted(intervals)
        assert all(a[1]<=b[0] for a,b in zip(pairs,pairs[1:]))
    def blocked(t,intervals):
        return any(a<t["last"] and t["i"]<z for a,z in intervals)
    return [t for t in items if t["event"] in required or
            not (blocked(t,double) or blocked(t,by_symbol[t["symbol"]]))]


def contribution(t,virtual,market,grid):
    if t["event"] in virtual:
        n = t["last"]-t["i"]
        return np.zeros(n+1),np.zeros(n)
    return exact.limit.hull.signed(t,market,grid),exact.limit.rank.exposure(t,market)


def envelope(items,required,virtual,market,grid,actual):
    """Compound exact flat-block terminals. Relax the final partial block for the peak."""
    allowed = compatible(items,required)
    paths = {t["event"]:contribution(t,virtual,market,grid) for t in allowed}
    assert len(paths)==len(allowed) and virtual<=required<=paths.keys()
    groups = source.early.access.blocks(allowed) if actual else [(None,allowed)]
    selected,factors = [],[]
    running = peak = c.CAPITAL
    for _,block in groups:
        fixed = [t for t in block if t["event"] in required]
        before,_ = extra.optimize(fixed,paths,required)
        after,chosen = extra.optimize(block,paths,required)
        assert before<=after+1.e-8
        selected.extend(chosen)
        if actual:
            # An optimistic peak can skip all mandatory costs within this block,
            # but no unrealized intra-block gain is carried into the next block.
            positive = {t["event"]:np.maximum(0.,paths[t["event"]][0])+1.e-12 for t in block}
            relaxed = chain.mk.compute(block,positive)
            assert relaxed["end"]+1.e-5>=after*c.CAPITAL
            peak = max(peak,running*relaxed["peak"]/c.CAPITAL)
        running *= after
        factors.append((before,after))
    bounds = dict(terminal=running,fixed=c.CAPITAL*prod(a for a,_ in factors),compatible=len(allowed))
    if actual:
        bounds.update(peak_upper=peak,blocks=extra.necessary(factors))
    return selected,bounds


def measure(items,record,market,grid,seat,actual):
    funded = {v["event"] for v in record["accepted"]}
    virtual = set(record["virtual"])
    assert not funded & virtual and len(funded)==record["trades"]
    required = funded|virtual
    chosen,bounds = envelope(items,required,virtual,market,grid,actual)
    ids = {t["event"] for t in chosen}
    assert required<=ids and len(ids)==len(chosen)
    # Verify both slots, including zero-exposure holds, in the original Swift replay.
    admitted,financed = policy.shadow.reserve(chosen,ids-virtual,grid,seat)
    assert admitted==ids
    base = c.allocate([t for t in financed if t["event"] in funded],market,grid)
    assert not base["skips"] and base["accepted"]==record["accepted"]
    exact.cost.check(bounds["fixed"],record["end"])
    check = c.allocate(financed,market,grid,sample_at=slice(None))
    assert not check["skips"] and check["trades"]==len(ids-virtual)
    exact.cost.check(bounds["terminal"],check["end"])
    witness = float(check["sampled_equity"].max())
    if actual:
        assert max(witness,record["highest"])<=bounds["peak_upper"]+1.e-5
    added = [v for v in check["accepted"] if v["event"] not in funded]
    return dict(plans=len(items),funded=len(funded),virtual=len(virtual),baseline=pins.prior.summary(record),
                diagnostic=bounds,witness_peak=witness,extra=len(added),extra_wins=sum(v["net"]>0 for v in added),
                witness={k:check[k] for k in ("end","trades","win","components","max_dd")})


def evaluate(inputs,ref,daily,closed,archived,timing,observer,seat):
    base,_,broad,market,grid = inputs
    book = policy.weeks.recover(base,broad,daily["added"])
    payer = policy.shadow.labels(book,ref["proof"])
    votes = clock.select(ref["proof"],closed,observer)
    keep = {k for k,v in votes.items() if v["allowed"]}
    if timing:
        assert votes==timing["proof"]
    selected = source.pc.subset(book,keep)
    alt = {chain.cap.key(t):t for t in selected["alternative"]}
    groups = dict(chain.cc.groups(selected["tickets"]))
    source.early.paired(groups)
    # Keep original representatives for every core contract, including the virtual seats.
    links = exact.reserve.match.links(book,broad)
    assert not links["absent"]
    mapping = links["mapping"]
    core,pool = [dict(chain.cc.groups(row["tickets"])) for row in (book,broad)]
    full = {}
    accounts = {}
    for k,items in groups.items():
        record = pins.prior.reserve(items,payer&keep,alt,market,grid,seat)
        if timing:
            assert all(record[field]==v for field,v in timing["accounts"][k].items()
                       if field not in ("impact","previous"))
        else:
            assert all(archived["chronological"][k][field]==v for field,v in pins.prior.summary(record).items())
        full[k],_ = (extra.frozen.align(core[k],pool[k],mapping) if k=="all" else
                     exact.combine(core[k],pool[k],set(mapping.values())))
        accounts[k] = measure(full[k],record,market,grid,seat,k in ("all","matched"))
    source.early.paired(full)
    return accounts


def main(root):
    out = root/"okx26-mac-clock-spares.json.gz"
    if out.exists():
        raise FileExistsError(out)
    timing = p.archive(pins.SOURCE,pins.SHA)
    old = p.archive(clock.SOURCE,clock.SHA)
    daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    original = p.archive(extra.frozen.SOURCE,extra.frozen.SHA)
    result,start = policy.weeks.watch.prior.baseline()
    assert all(timing["sources"][v.name]==o.sha(v) for v in map(Path,[clock.__file__,clock.RULE,
               pins.prior.__file__,c.__file__]))
    assert all(doc[k]==result[k] for doc in (timing,old,daily,original) for k in ("versions","risk","costs"))
    closed = {k:(end,old["periods"][k]["contributions"]) for k,(_,end) in source.WINDOWS.items() if k!="recent"}
    periods = {}
    with tempfile.TemporaryDirectory() as tmp:
        observer = clock.build(Path(tmp))
        seat = policy.shadow.seat.build(Path(tmp))
        for name in chain.WINDOWS:
            rows = evaluate(start(name),original["periods"][name],daily["periods"][name],
                            closed,old["periods"][name],timing["periods"].get(name),observer,seat)
            periods[name] = rows
            a = rows["all"]
            print(name,a["funded"],a["virtual"],round(a["diagnostic"]["peak_upper"],2),
                  [round(v["diagnostic"]["terminal"],2) for v in rows.values()],flush=True)
    result.update(periods=periods,windows=chain.WINDOWS,hindsight_only=True,target=extra.TARGET)
    result["inputs"].extend([pins.SHA,clock.SHA,policy.weeks.SHA,extra.frozen.SHA])
    files = [__file__,extra.__file__,extra.frozen.__file__,pins.__file__,clock.__file__,clock.RULE,
             pins.prior.__file__,source.__file__,source.early.access.__file__,source.pc.__file__,
             policy.weeks.__file__,policy.shadow.__file__,policy.shadow.seat.__file__,policy.shadow.seat.RULE,
             exact.__file__,exact.reserve.match.__file__,exact.limit.hull.__file__,exact.limit.rank.__file__,
             exact.limit.__file__,exact.cost.__file__,chain.mk.__file__,chain.mk.oc.__file__,c.__file__]
    result["sources"].update({v.name:o.sha(v) for v in map(Path,files)})
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
