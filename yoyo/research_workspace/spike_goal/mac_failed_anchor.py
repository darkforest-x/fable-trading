"""Add opposite V3 confirmations through a prior Mac V4.2 protection level.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_failed_anchor <directory>
Only a published quote and the new signal close matter. No stop fill,
eventual outcome or seat assignment of the context quote is required.
"""
from math import isfinite
from pathlib import Path
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_clock_release as archive
from . import mac_week_anchor as anchor
from . import observe as o
from . import peers as p

frozen,clock,policy = archive.frozen,archive.clock,archive.policy
source,prior = frozen.source,archive.prior
PREFIX = "FailedAnchor/"


def select(items,market,grid,observer):
    """Query the latest earlier opposite quote in the same symbol and signal week.

    Reuse Swift's as-of stream by reversing the direction of V3 queries only.
    At a simultaneous publication the original score and ID settle ties.
    """
    actual = {t["event"]:t for t in items if not t["draw"]}
    assert len(actual)==sum(not t["draw"] for t in items)
    events = anchor.messages([t if anchor.family(k)=="V4.2" else dict(t,side=-t["side"])
                              for k,t in actual.items()],grid)
    parents = anchor.verify(events,observer)
    proof = {}
    for k,first in parents.items():
        if not first:
            continue
        t,q = actual[k],actual[first]
        i,s,side = t["i"]-1,t["symbol"],t["side"]
        at,close = int(grid[i]),float(market[s][0][i])
        assert q["time"]<at==t["time"]-o.FIVE and s==q["symbol"] and side==-q["side"]
        assert q["time"]-o.FIVE<=at and q["side"]*(q["price"]-q["stop"])>0
        assert isfinite(close) and close>0 and t["i"]>0
        proof[k] = dict(parent=first,quote=q["time"],stop=q["stop"],symbol=s,side=side,
                        signal=at,close=close,keep=side*(close-q["stop"])>0)
    return proof


def replay(book,labels,closed,market,grid,obs,seat):
    payer = policy.shadow.labels(book,labels)
    decisions = clock.select(labels,closed,obs)
    keys = {k for k,v in decisions.items() if v["allowed"]}
    selected = source.pc.subset(book,keys)
    groups = dict(chain.cc.groups(selected["tickets"]))
    source.early.paired(groups)
    alt = {chain.cap.key(t):t for t in selected["alternative"]}
    accounts = {}
    for k,ts in groups.items():
        value = prior.reserve(ts,keys&payer,alt,market,grid,seat)
        accounts[k] = dict(prior.summary(value),accepted=value["accepted"],virtual=value["virtual"])
    return decisions,accounts,groups,keys & payer


def capacity(items,eligible,account,market,grid):
    """After chronological decisions, relax reservations, losses and drawdown."""
    pool = [t for t in items if t["event"] in eligible]
    paths = {t["event"]:chain.mk.fractions(t,market,grid) for t in pool}
    assert len(paths)==len(pool)
    limit = chain.mk.compute(pool,paths)
    assert account["highest"]<=limit["peak"]+1.e-5 and account["end"]<=limit["end"]+1.e-5
    return dict(eligible=len(pool),peak=limit["peak"],terminal=limit["end"])


def evaluate(inputs,daily,ref,gates,closed,old,timing,watch,obs,seat):
    raw,_,broad,market,grid = inputs
    base = policy.weeks.recover(raw,broad,daily["added"])
    original,before,_,paid = replay(base,ref["proof"],closed,market,grid,obs,seat)
    for k,v in before.items():
        assert prior.summary(v)==old[k]["baseline"] and len(v["virtual"])==old[k]["virtual"]
        if timing:
            assert timing["proof"]==original
            assert all(v[f]==timing["accounts"][k][f] for f in ("accepted","virtual"))
    policy.shadow.labels(broad,gates)
    evidence = select(broad["tickets"],market,grid,watch)
    ids = {k for k,v in evidence.items() if v["keep"]}
    full,route = source.audit.append(base,broad,ids,PREFIX)
    added = set(route["added"])
    labels = dict(ref["proof"])
    for k in sorted(added):
        assert k.startswith(PREFIX) and k not in labels
        parent = k.removeprefix(PREFIX)
        assert parent in ids and evidence[parent]["signal"]==gates[parent]["signal"]
        labels[k] = gates[parent]
    decisions,after,groups,eligible = replay(full,labels,closed,market,grid,obs,seat)
    assert all(decisions[k]==v for k,v in original.items()) and eligible-added==paid
    source.early.paired({k:[t for t in ts if t["event"] in eligible] for k,ts in groups.items()})
    for k,v in after.items():
        effect = chain.effect(before[k],v,added)
        v.update(effect=effect,baseline=prior.summary(before[k]),candidates=len(groups[k]),
                 upper=capacity(groups[k],eligible,v,market,grid))
    return dict(accounts=after,opposite=evidence,route=route,triggered=len(ids),
                broad=len(gates),filtered={k:decisions[k] for k in sorted(added)},
                new_eligible=len(eligible-paid),core=len(original),core_eligible=len(paid))


def main(root):
    out = root/"okx26-mac-failed-anchor.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(archive.SOURCE,archive.SHA)
    timing = p.archive(frozen.pins.SOURCE,frozen.pins.SHA)
    fixed = p.archive(clock.SOURCE,clock.SHA)
    daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    base = p.archive(frozen.extra.frozen.SOURCE,frozen.extra.frozen.SHA)
    funding = p.archive(policy.shadow.SOURCE,policy.shadow.SHA)
    result,start = policy.weeks.watch.prior.baseline()
    for doc in (old,timing,fixed,daily,base,funding):
        assert all(result[k]==doc[k] for k in ("versions","risk","costs"))
    for path in map(Path,[clock.__file__,clock.RULE,prior.__file__,policy.shadow.seat.RULE,c.__file__]):
        assert old["sources"][path.name]==o.sha(path)
    closed = {k:(end,fixed["periods"][k]["contributions"]) for k,(_,end) in source.WINDOWS.items()
              if k!="recent"}
    periods = {}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        watch,obs,seat = anchor.build(folder),clock.build(folder),policy.shadow.seat.build(folder)
        for name in chain.WINDOWS:
            row = evaluate(start(name),daily["periods"][name],base["periods"][name],
                           funding["periods"][name]["full"]["proof"],closed,old["periods"][name],
                           timing["periods"].get(name),watch,obs,seat)
            periods[name] = row
            a = row["accounts"]["all"]
            print(name,row["triggered"],len(row["route"]["added"]),a["effect"]["added"],
                  round(a["end"],2),round(a["max_dd"]*100,2),round(a["upper"]["peak"],2),flush=True)
    result.update(windows=chain.WINDOWS,periods=periods,inputs=list(dict.fromkeys(
                  [*old["inputs"],archive.SHA,policy.shadow.SHA,frozen.pins.SHA,
                   clock.SHA,policy.weeks.SHA,frozen.extra.frozen.SHA])),sources=dict(old["sources"]))
    files = [__file__,archive.__file__,anchor.__file__,anchor.RULE,source.audit.__file__,
             source.audit.rec.half.add.__file__,chain.__file__,chain.mk.__file__,chain.cc.__file__]
    result["sources"].update({v.name:o.sha(v) for v in map(Path,files)})
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
