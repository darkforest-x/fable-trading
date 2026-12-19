"""Expand only the calendar candidate's invitation list to all six Mac clocks.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_calendar_pool <directory>
Freeze chronological allocations first. Then bound how many expiry blocks
would require changing the paid roster, even without virtual obligations.
Never return or trade the hindsight selection.
"""
from math import prod
from pathlib import Path
import sys
import tempfile

import numpy as np

from . import after_m1 as chain
from . import capital as c
from . import mac_failed_anchor as rule
from . import observe as o
from . import peers as p

policy,frozen = rule.policy,rule.frozen
exact = frozen.exact
check = exact.cost.check


def merge(core,extra,a,b):
    """Use the original calendar representative, including its original matched cohort."""
    links = exact.reserve.match.links(core,extra)
    mapping = links["mapping"]
    assert not links["absent"] and mapping.keys()==a.keys()
    assert all(a[k]==b[v] for k,v in mapping.items())
    skip = set(mapping.values())
    names = {k:(k+"#supplement" if k in a else k) for k in b if k not in skip}
    labels = {**a,**{q:b[k] for k,q in names.items()}}
    assert len(labels)==len(b)
    book = {kind:core[kind]+[dict(t,event=names[t["event"]]) for t in extra[kind] if t["event"] in names]
            for kind in ("tickets","alternative")}
    left,right,actual = [dict(chain.cc.groups(row["tickets"])) for row in (core,extra,book)]
    for k,ts in actual.items():
        expected,_ = exact.combine(left[k],right[k],skip)
        assert ts==expected
    assert len({chain.cc.contract(t) for t in actual["all"]})==len(labels)
    rule.source.early.paired(actual)
    return book,labels,len(links["roundoff"])


def requirement(blocks,col,target=100000.):
    """A marked peak gets the current partial block free, a relaxed lower bound.

    Each prior block starts flat. With k changes the best terminal ratio uses
    the k largest improvements. The current intrablock optimistic peak is
    multiplied only by earlier settled capital, never another open peak.
    """
    assert blocks and all(0<b[col]<=b["free"]+1.e-8 and b["free"]<=b["peak"]+1.e-8 for b in blocks)
    raw = [(v[col],v["free"]) for v in blocks]
    terminal = frozen.extra.necessary(raw,target)
    peaks = [c.CAPITAL]*(len(blocks)+1)
    for i,b in enumerate(blocks):
        prefix = frozen.extra.necessary(raw[:i],target)["maxima"] if i else [c.CAPITAL]
        for k in range(len(peaks)):
            peaks[k] = max(peaks[k],prefix[min(k,i)]*b["peak"])
    assert all(a<=z+1.e-5 for a,z in zip(terminal["maxima"],peaks))
    return dict(terminal=terminal,peak=dict(maxima=peaks,
                minimum=next((j for j,v in enumerate(peaks) if v>target),None)))


def upper(items,before,after,market,grid,real):
    """Keep signed native marks and same-coin restrictions; allow every eligible subset."""
    required = {r["event"] for r in before["accepted"]}
    fixed = [t for t in items if t["event"] in required]
    baseline = c.allocate(fixed,market,grid)
    assert not baseline["skips"] and baseline["accepted"]==before["accepted"]
    paths = {t["event"]:(exact.limit.hull.signed(t,market,grid),exact.limit.rank.exposure(t,market))
             for t in items}
    assert len(paths)==len(items)
    chosen = dict(original=[],kept=[],free=[])
    blocks = []
    for _,block in (rule.source.early.access.blocks(items) if real else [(None,items)]):
        core = [t for t in block if t["event"] in required]
        compatible = frozen.compatible(block,required & {t["event"] for t in block})
        base,orig = frozen.extra.optimize(core,paths,required)
        held,must = frozen.extra.optimize(compatible,paths,required)
        free,any_set = frozen.extra.optimize(block,paths,set())
        assert 0<base<=held+1.e-8 and held<=free+1.e-8
        chosen["original"].extend(orig)
        chosen["kept"].extend(must)
        chosen["free"].extend(any_set)
        row = dict(original=base,kept=held,free=free)
        if real:
            positive = {t["event"]:np.maximum(paths[t["event"]][0],0.)+1.e-12 for t in block}
            row["peak"] = chain.mk.compute(block,positive)["peak"]/c.CAPITAL
        blocks.append(row)
    result = dict(eligible=len(items))
    for k,selected in chosen.items():
        account = c.allocate(selected,market,grid)
        assert not account["skips"] and len(selected)==account["trades"]
        check(c.CAPITAL*prod(v[k] for v in blocks),account["end"])
        retained = len(required & {t["event"] for t in selected})
        if k!="free":
            assert retained==before["trades"]
        result[k] = dict(retained=retained,**{q:account[q] for q in ("end","win","trades","max_dd","components")})
    check(result["original"]["end"],before["end"])
    assert result["free"]["end"]>=after["end"]-1.e-5
    if real:
        for col in ("original","kept"):
            result[col]["changes"] = requirement(blocks,col)
            check(result[col]["changes"]["terminal"]["maxima"][-1],result["free"]["end"])
        result["peak"] = result["original"]["changes"]["peak"]["maxima"][-1]
        assert result["peak"]+1.e-5>=max(before["highest"],after["highest"],result["free"]["end"])
        result["blocks"] = len(blocks)
    return result


def evaluate(inputs,daily,ref,reference,gates,closed,obs,seat):
    raw,_,broad,market,grid = inputs
    base = policy.weeks.recover(raw,broad,daily["added"])
    votes,before,_,paid = rule.replay(base,ref["proof"],closed,market,grid,obs,seat)
    for k,v in before.items():
        assert rule.prior.summary(v)==reference[k]["baseline"]
        assert len(v["virtual"])==reference[k]["virtual"]
    policy.shadow.labels(broad,gates)
    full,labels,roundoff = merge(base,broad,ref["proof"],gates)
    decisions,after,groups,eligible = rule.replay(full,labels,closed,market,grid,obs,seat)
    assert all(decisions[k]==v for k,v in votes.items()) and eligible & votes.keys()==paid
    selected = {k:[t for t in ts if t["event"] in eligible] for k,ts in groups.items()}
    rule.source.early.paired(selected)
    out = {}
    for k,v in after.items():
        extra = labels.keys()-votes.keys()
        effect = chain.effect(before[k],v,extra)
        out[k] = dict(chronological=v,baseline=rule.prior.summary(before[k]),effect=effect,
                      candidates=len(groups[k]),prior_eligible=len(paid) if k=="all" else None,
                      diagnostic=upper(selected[k],before[k],v,market,grid,k in ("all","matched")))
    return dict(accounts=out,full=len(labels),roundoff=roundoff,prior=len(votes))


def main(root):
    out = root/"okx26-mac-calendar-pool.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(rule.archive.SOURCE,rule.archive.SHA)
    fixed = p.archive(rule.clock.SOURCE,rule.clock.SHA)
    daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    base = p.archive(frozen.extra.frozen.SOURCE,frozen.extra.frozen.SHA)
    funding = p.archive(policy.shadow.SOURCE,policy.shadow.SHA)
    result,start = policy.weeks.watch.prior.baseline()
    for doc in (old,fixed,daily,base,funding):
        assert all(result[k]==doc[k] for k in ("versions","risk","costs"))
    for path in map(Path,[rule.clock.RULE,rule.prior.__file__,policy.shadow.seat.RULE,c.__file__]):
        assert old["sources"][path.name]==o.sha(path)
    closed = {k:(end,fixed["periods"][k]["contributions"]) for k,(_,end) in rule.source.WINDOWS.items()
              if k!="recent"}
    periods = {}
    with tempfile.TemporaryDirectory() as tmp:
        obs,seat = rule.clock.build(Path(tmp)),policy.shadow.seat.build(Path(tmp))
        for name in chain.WINDOWS:
            row = evaluate(start(name),daily["periods"][name],base["periods"][name],
                           old["periods"][name],funding["periods"][name]["full"]["proof"],closed,obs,seat)
            periods[name] = row
            a = row["accounts"]["all"]
            d = a["diagnostic"]
            print(name,d["eligible"],round(a["chronological"]["end"],2),round(d["free"]["end"],2),
                  round(d["peak"],2),d["original"]["changes"]["peak"]["minimum"],flush=True)
    result.update(windows=chain.WINDOWS,periods=periods,inputs=list(dict.fromkeys(
                  [*old["inputs"],rule.archive.SHA,policy.shadow.SHA,rule.clock.SHA,policy.weeks.SHA,
                   frozen.extra.frozen.SHA])),sources=dict(old["sources"]))
    files = [__file__,rule.__file__,rule.archive.__file__,frozen.__file__,frozen.extra.__file__,exact.__file__,
             exact.limit.hull.__file__,exact.limit.rank.__file__,rule.source.early.access.__file__,
             chain.__file__,chain.mk.__file__,chain.cc.__file__]
    result["sources"].update({v.name:o.sha(v) for v in map(Path,files)})
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
