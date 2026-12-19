"""Route Mac calendar proposals through strictly earlier longer-chart quotes.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_higher_anchor <directory>
Use the six-clock economic representative's original source, including the
stored first-arrival feed index. Observe prior quotes, never their outcomes.
Transfer decisions at the normal delayed quotation, before slot allocation.
"""
from collections import Counter
from pathlib import Path
import sys
import tempfile

from . import after_m1 as chain
from . import after_mid as mid
from . import capital as c
from . import mac_calendar_pool as pool
from . import observe as o
from . import peers as p

rule,policy,frozen = pool.rule,pool.policy,pool.frozen
anchor = rule.anchor
SOURCE = p.ROOT/"exp-spike-mac-calendar-pool-okx26-20261219-v1"/"okx26-mac-calendar-pool.json.gz"
SHA = "326c54b56ad97be8473fca32aebe7d6bd16f58bbbe6d80e4473a4f88f5d12b1f"
CHART = {"Mac5":5,"Mac15":15,"V4.2-both":15,"M30":30,"H1":60,"H2":120,"V3":240,"H4Struct":240}


def minutes(event,picks):
    """Unprefixed standing orders are the local M15 dual and the H4 V3."""
    feed,_,key = event.partition("/")
    if feed=="Weekly":
        assert key.startswith("V3/") and picks[key] in (0,1)
        return (15,5)[picks[key]]
    return CHART[feed]


def observe(items,grid,picks,exe):
    """Look up the latest publication regardless of its side, then test direction.

    Key by signal week, symbol and queried chart. A publication can qualify
    several strictly shorter charts but never its own or a simultaneous signal.
    """
    real = {t["event"]:t for t in items if not t["draw"]}
    frames = {k:minutes(k,picks) for k in real}
    queries = sorted(set(frames.values()))
    events = []
    for k,t in real.items():
        at = int(grid[t["i"]-1])
        assert at==t["time"]-o.FIVE and t["side"] in (-1,1)
        week = anchor.day.pace.week_window(at)["week"]
        for q in queries:
            if q<=frames[k]:
                publish = q<frames[k]
                events.append(dict(event=k,key=f'{week}/{t["symbol"]}/{q}',publish=publish,
                                   time=t["time"] if publish else at,score=t["score"]))
    events.sort(key=lambda r:(r["time"],r["publish"],-r["score"],r["event"]))
    refs = anchor.verify(events,exe)
    assert refs.keys()==real.keys()
    proof = {}
    for k,parent in refs.items():
        t = real[k]
        at = t["time"]-o.FIVE
        if parent:
            lead = real[parent]
            assert frames[parent]>frames[k] and lead["time"]<at and lead["symbol"]==t["symbol"]
            assert anchor.day.pace.week_window(lead["time"]-o.FIVE)["week"]==anchor.day.pace.week_window(at)["week"]
        proof[k] = dict(signal=at,chart=frames[k],source=parent,side=t["side"],
                        keep=bool(parent) and real[parent]["side"]==t["side"])
    return proof


def evaluate(inputs,daily,ref,old,gates,closed,picks,exe,obs,seat):
    raw,_,broad,market,grid = inputs
    base = policy.weeks.recover(raw,broad,daily["added"])
    full,labels,count = pool.merge(base,broad,ref["proof"],gates)
    assert count==old["roundoff"]
    earlier,before,_,paid = rule.replay(full,labels,closed,market,grid,obs,seat)
    for k,v in before.items():
        assert v==old["accounts"][k]["chronological"]
    evidence = observe(broad["tickets"],grid,picks,exe)
    by_terms = {chain.cc.contract(t):t["event"] for t in broad["tickets"] if not t["draw"]}
    aligned = {t["event"]:by_terms[chain.cc.contract(t)] for t in full["tickets"] if not t["draw"]}
    assert len(aligned)==len(by_terms)==len(evidence)==len(set(aligned.values()))
    assert all(labels[k]==gates[v] for k,v in aligned.items())
    keep = {k for k,v in aligned.items() if evidence[v]["keep"]}
    selected = rule.source.pc.subset(full,keep)
    latest,after,groups,eligible = rule.replay(selected,{k:v for k,v in labels.items() if k in keep},
                                              closed,market,grid,obs,seat)
    assert latest=={k:earlier[k] for k in keep} and eligible==paid&keep
    rule.source.early.paired({k:[r for r in ts if r["event"] in eligible] for k,ts in groups.items()})
    for k,a in after.items():
        a.update(baseline=rule.prior.summary(before[k]),effect=chain.effect(before[k],a,set()),
                 candidates=len(groups[k]),upper=rule.capacity(groups[k],eligible,a,market,grid))
    result = dict(accounts=after,observed=evidence,passed=len(keep),aligned={k:v for k,v in aligned.items() if k!=v},
                  referenced=sum(bool(q["source"]) for q in evidence.values()),
                  charts=dict(Counter(v["chart"] for v in evidence.values())))
    k = rule.archive.ETH
    if k in aligned:
        a = after["all"]
        q = evidence[aligned[k]]
        result["eth"] = dict(query=q,lead=evidence.get(q["source"]),eligible=k in eligible,
                             virtual=k in a["virtual"],trade=next((v for v in a["accepted"] if v["event"]==k),None))
    return result


def main(root):
    out = root/"okx26-mac-higher-anchor.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(SOURCE,SHA)
    fixed = p.archive(rule.clock.SOURCE,rule.clock.SHA)
    daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    base = p.archive(frozen.extra.frozen.SOURCE,frozen.extra.frozen.SHA)
    funding = p.archive(policy.shadow.SOURCE,policy.shadow.SHA)
    early = p.archive(chain.HIST/"okx26-early-week-capital.json.gz",mid.EARLY)
    later = p.archive(chain.study.BASE,chain.study.PRIOR)
    result,start = policy.weeks.watch.prior.baseline()
    for doc in (old,fixed,daily,base,funding,early,later):
        assert all(result[k]==doc[k] for k in ("versions","risk","costs"))
    for path in map(Path,[pool.__file__,rule.__file__,rule.clock.RULE,policy.shadow.seat.RULE,c.__file__]):
        assert old["sources"][path.name]==o.sha(path)
    closed = {k:(end,fixed["periods"][k]["contributions"]) for k,(_,end) in rule.source.WINDOWS.items()
              if k!="recent"}
    periods = {}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        exe,obs,seat = anchor.build(folder),rule.clock.build(folder),policy.shadow.seat.build(folder)
        for name in chain.WINDOWS:
            picks = (early if name in chain.early.history.WINDOWS else later)["periods"][name]["picks"]
            row = evaluate(start(name),daily["periods"][name],base["periods"][name],
                           old["periods"][name],funding["periods"][name]["full"]["proof"],closed,picks,exe,obs,seat)
            periods[name] = row
            a = row["accounts"]["all"]
            print(name,row["passed"],a["upper"]["eligible"],a["trades"],round(a["end"],2),
                  round(a["max_dd"]*100,2),round(a["upper"]["peak"],2),flush=True)
    result.update(windows=chain.WINDOWS,periods=periods,inputs=list(dict.fromkeys(
                  [*old["inputs"],SHA,mid.EARLY,chain.study.PRIOR])),sources=dict(old["sources"]))
    files = [__file__,anchor.__file__,anchor.RULE,chain.first.__file__,chain.early.__file__,chain.cc.__file__]
    result["sources"].update({v.name:o.sha(v) for v in map(Path,files)})
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
