"""One missed paid allocation in the ranking account, never the target account.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_coin_miss <directory>
Existing reservation notifications remain unchanged. Revalue the reference's
remaining original receipts at updated sizes before recomputing its ranking.
Only one prior half can change in each case. No scenario is used for trading.
"""
from collections import Counter
from pathlib import Path
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_coin_clock as clock
from . import mac_watch_one_miss as missed
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-coin-clock-okx26-20261219-v1"/"okx26-mac-coin-clock.json.gz"
SHA = "e4cc89e2b9aee0eb88fe718335e8c87ba15a313eeff0ecf65e97161750396bf0"
LOSS = p.ROOT/"exp-spike-mac-watch-one-miss-okx26-20261219-v1"/"okx26-mac-watch-one-miss.json.gz"
DIGEST = "231ef29396681c871bb0c0d579a09a8877302af928fc244ba879de1cc1746530"
policy,source,prior = clock.policy,clock.source,clock.prior


def lowest(net):
    return min(net,key=lambda s:(net[s],s))


def summarize(groups,normal):
    counts = Counter({k:len(v) for k,v in groups.items()})
    return dict(original=normal,count=sum(counts.values()),changed=sum(counts.values())-counts[normal],
                frequency=dict(counts),cases=groups)


def perturb(book,market,grid,ref,old,known=None):
    eligible = policy.shadow.labels(book,ref["proof"])
    record = ref["accounts"]["all"]
    keys = {t["event"] for t in record["accepted"]}
    assert keys<=eligible
    orders = [t for t in book["tickets"] if not t["draw"] and t["event"] in keys]
    base = c.allocate(orders,market,grid)
    assert len(keys)==len(orders) and not base["skips"] and base["accepted"]==record["accepted"]
    assert prior.contributions(ref)==old["contributions"]
    normal = lowest(old["contributions"])
    groups,example = {},{}
    for event in sorted(keys):
        current = c.allocate([t for t in orders if t["event"]!=event],market,grid)
        assert not current["skips"] and current["trades"]==len(orders)-1
        if known is not None:
            assert all(known[event][k]==v for k,v in missed.compact(current).items())
        net = prior.contributions(dict(accounts=dict(all=current),proof=ref["proof"]))
        coin = lowest(net)
        example.setdefault(coin,net)
        groups.setdefault(coin,[]).append(event)
    return summarize(groups,normal),example


def schedule(closed,name,net):
    """Replace one independent fixed half. No optimizer or next-window data."""
    assert name in closed and name!="recent"
    return {**closed,name:(closed[name][0],net)}


def replay(book,market,grid,ref,calendar,old,when,exe,seat):
    proof = clock.select(ref["proof"],calendar,exe)
    reference = old["proof"]
    cutoff = calendar[when][0] if when else 0
    assert all(reference[k]==v for k,v in proof.items() if v["signal"]<=cutoff)
    if when=="preceding":
        assert all(reference[k]==v for k,v in proof.items() if v["signal"]>calendar["primary"][0])
    keys = {k for k,v in proof.items() if v["allowed"]}
    sub = source.pc.subset(book,keys)
    alt = {chain.cap.key(t):t for t in sub["alternative"]}
    eligible = policy.shadow.labels(book,ref["proof"])&keys
    groups = dict(chain.cc.groups(sub["tickets"]))
    prior.early.paired(groups)
    out = {}
    for label,items in groups.items():
        a = prior.reserve(items,eligible,alt,market,grid,seat)
        if not when:
            assert all(old["accounts"][label][k]==v for k,v in prior.summary(a).items())
            assert old["accounts"][label]["accepted"]==a["accepted"]
        out[label] = prior.summary(a)
    return out


def main(root):
    out = root/"okx26-mac-coin-miss.json.gz"
    if out.exists():
        raise FileExistsError(out)
    timing = p.archive(SOURCE,SHA)
    omission = p.archive(clock.SOURCE,clock.SHA)
    loss = p.archive(LOSS,DIGEST)
    assert all(timing["sources"][v.name]==o.sha(v) for v in map(Path,[clock.__file__,clock.RULE,prior.__file__,c.__file__]))
    assert loss["sources"][Path(missed.__file__).name]==o.sha(Path(missed.__file__))
    result,start = policy.weeks.watch.prior.baseline()
    daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    reference = p.archive(source.desk.history.SOURCE,source.desk.history.SHA)["periods"]
    engine,(book,market,grid,ref,_) = source.earlier()
    for doc in (timing,omission,loss,engine,daily):
        assert all(result[k]==doc[k] for k in ("versions","risk","costs"))
    fixed = omission["periods"]
    name = prior.early.rec.NAME
    records = {}
    examples = {}
    records[name],examples[name] = perturb(book,market,grid,ref,fixed[name])
    closed = {k:(end,fixed[k]["contributions"]) for k,(_,end) in source.WINDOWS.items() if k!="recent"}
    for name in chain.WINDOWS:
        if name=="recent":
            continue
        base,_,broad,market,grid = start(name)
        book = policy.weeks.recover(base,broad,daily["periods"][name]["added"])
        records[name],examples[name] = perturb(book,market,grid,reference[name],fixed[name],
                                             loss["periods"][name]["cases"]["all"])
        previous = fixed[name]["choice"]["previous"]
        r = records[previous]
        assert r["original"]==fixed[name]["choice"]["symbol"]
        r["next"] = name
        r["successor"] = {s:{k:prior.summary(v) for k,v in fixed[name]["cases"].get(s,fixed[name]["base"]).items()}
                          for s in r["frequency"]}
        print(previous,r["count"],r["changed"],r["frequency"],flush=True)
    name = "recent"
    base,_,broad,market,grid = start(name)
    book = policy.weeks.recover(base,broad,daily["periods"][name]["added"])
    rolling = timing["periods"][name]
    with tempfile.TemporaryDirectory() as tmp:
        exe = clock.build(Path(tmp))
        seat = policy.shadow.seat.build(Path(tmp))
        def run(cells,when=None):
            return replay(book,market,grid,reference[name],cells,rolling,when,exe,seat)
        ordinary = run(closed)
        for k in ("preceding","primary"):
            record = records[k]
            record["rolling"] = {s:ordinary if s==record["original"] else run(schedule(closed,k,net),k)
                                 for s,net in examples[k].items()}
            print(k,record["frequency"],{s:round(v["all"]["end"],2) for s,v in record["rolling"].items()})
    result.update(windows=source.WINDOWS,periods=records,normal=ordinary,influence_only=True)
    result["inputs"] = timing["inputs"]+[SHA,DIGEST]
    result["sources"] = dict(timing["sources"])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,missed.__file__])})
    with out.open("xb") as f:
        f.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
