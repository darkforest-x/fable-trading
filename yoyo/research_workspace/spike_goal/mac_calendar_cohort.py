"""Measure calendar admission dependence on later OKX26 history availability.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_calendar_cohort <directory>
Freeze only the set that can enter the slot queue. The full original market
context and the completed ranking accounts remain unchanged in both arms.
"""
from collections import defaultdict
from math import fsum
from pathlib import Path
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_anchor_miss as saved
from . import mac_start_cohort as cohort
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-start-cohort-okx26-20261219-v1"/"okx26-mac-start-cohort.json.gz"
SHA = "094edc34ec07d2548ce4c536303439e857a6ef39b88ddaacf7d29367c1c1fec3"
rule,policy,frozen = saved.rule,saved.policy,saved.frozen


def omitted(before,labels,removed):
    """Group only paid outcomes; a removed virtual reservation can still alter the account."""
    net = defaultdict(list)
    for v in before["accepted"]:
        k = v["event"]
        if k in removed:
            net[labels[k]["symbol"]].append(v["net"])
    return {k:dict(n=len(v),net=fsum(v)) for k,v in net.items()}


def compare(book,labels,ready,original,market,grid,closed,obs,seat,expanded):
    early,before,_,old = rule.replay(book,labels,closed,market,grid,obs,seat)
    subset,removed = cohort.cohort(book,ready)
    kept = {k:v for k,v in labels.items() if v["symbol"] in ready}
    assert removed==labels.keys()-kept.keys()
    votes,after,groups,eligible = rule.replay(subset,kept,closed,market,grid,obs,seat)
    assert eligible==old-removed and votes=={k:early[k] for k in kept}
    rule.source.early.paired({k:[t for t in group if t["event"] in eligible] for k,group in groups.items()})
    for k,v in after.items():
        a = before[k]
        if expanded:
            assert all(original[k][f]==value for f,value in a.items())
        else:
            assert rule.prior.summary(a)==original[k]["baseline"]
        effect = rule.prior.decompose(a,v,removed)
        direct = omitted(a,labels,removed)
        assert abs(fsum(q["net"] for q in direct.values())-effect["omitted_net"])<1.e-6
        assert sum(q["n"] for q in direct.values())==effect["omitted_fills"]
        assert not set(v["virtual"]) & removed
        assert all(t["symbol"] in ready for t in groups[k])
        v.update(prior=rule.prior.summary(a),effect=effect,removed=direct,
                 candidates=len(groups[k]),upper=rule.capacity(groups[k],eligible,v,market,grid))
    return dict(accounts=after,raw=len(labels),excluded=len(removed),excluded_eligible=len(old-eligible))


def evaluate(inputs,daily,ref,gates,expanded,ready,closed,obs,seat):
    raw,_,broad,market,grid = inputs
    base = policy.weeks.recover(raw,broad,daily["added"])
    keys = {k for k,v in expanded["opposite"].items() if v["keep"]}
    full,route = rule.source.audit.append(base,broad,keys,rule.PREFIX)
    assert route==expanded["route"]
    labels = {**ref["proof"],**{k:gates[k.removeprefix(rule.PREFIX)] for k in route["added"]}}
    books = {"calendar":(base,ref["proof"]),"expanded":(full,labels)}
    return {k:compare(book,proof,ready,expanded["accounts"],market,grid,closed,obs,seat,k=="expanded")
            for k,(book,proof) in books.items()}


def main(root):
    out = root/"okx26-mac-calendar-cohort.json.gz"
    if out.exists():
        raise FileExistsError(out)
    first = p.archive(p.REVIEWS,p.INPUTS["reviews"])["first"]
    old = p.archive(SOURCE,SHA)
    eligibility = cohort.freeze(first,min(a for a,_ in chain.WINDOWS.values()))
    assert old["eligibility"]==eligibility and len(eligibility["ready"])==18 and len(first)==26
    expanded = p.archive(saved.SOURCE,saved.SHA)
    fixed = p.archive(rule.clock.SOURCE,rule.clock.SHA)
    daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    base = p.archive(frozen.extra.frozen.SOURCE,frozen.extra.frozen.SHA)
    funding = p.archive(policy.shadow.SOURCE,policy.shadow.SHA)
    result,start = policy.weeks.watch.prior.baseline()
    for doc in (expanded,fixed,daily,base,funding,old):
        assert all(result[k]==doc[k] for k in ("versions","risk","costs"))
    for path in map(Path,[rule.__file__,rule.clock.RULE,policy.shadow.seat.RULE,c.__file__]):
        assert expanded["sources"][path.name]==o.sha(path)
    closed = {k:(end,fixed["periods"][k]["contributions"]) for k,(_,end) in rule.source.WINDOWS.items()
              if k!="recent"}
    periods = {}
    with tempfile.TemporaryDirectory() as tmp:
        obs,seat = rule.clock.build(Path(tmp)),policy.shadow.seat.build(Path(tmp))
        for name in chain.WINDOWS:
            row = evaluate(start(name),daily["periods"][name],base["periods"][name],
                           funding["periods"][name]["full"]["proof"],expanded["periods"][name],
                           set(eligibility["ready"]),closed,obs,seat)
            periods[name] = row
            print(name,[round(v["accounts"]["all"]["end"],2) for v in row.values()],flush=True)
    result.update(windows=chain.WINDOWS,periods=periods,eligibility=eligibility,
                  inputs=[*expanded["inputs"],saved.SHA,SHA,p.INPUTS["reviews"]],sources=dict(expanded["sources"]))
    files = [__file__,saved.__file__,cohort.__file__,cohort.universe.__file__,cohort.omit.__file__]
    result["sources"].update({v.name:o.sha(v) for v in map(Path,files)})
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
