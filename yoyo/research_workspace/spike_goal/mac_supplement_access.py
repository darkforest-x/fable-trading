"""Bound the entire archived calendar supplement supply, not a new policy.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_supplement_access <directory>
Unrestricted selection can use all proposals before funding or coin filters.
The count bound then allows outside winners from the complete six-clock plus
H8 reservoir. Never retain labels, optimal allocations or per-quote hindsight.
"""
from pathlib import Path
import sys
import tempfile

from . import mac_calendar_eight as month
from . import mac_stop_reclaim as reclaim
from . import mac_weekly_payoff as weekly
from . import mac_winner_budget as budget

rule,policy,history = month.rule,month.policy,month.history
chain,c,o,p = month.chain,month.c,month.o,month.p
PINS = {
    "failed-anchor":(history.SHA,rule.PREFIX,rule),
    "stop-reclaim":("300d9282a7e46a88861cadec19543ca6f68e97d54227a47f4b0300697195d0fa",reclaim.PREFIX,reclaim),
    "weekly-payoff":("88a4dd17252c43c0987b4718563f7fc563e2fb84e21f48dd285036a052330207",weekly.PREFIX,weekly),
    "calendar-eight":("61ebab61ea5fcfd643a047cd097e5e30abe41ce2d4afcaaf46d385809caeec3c",month.eight.PREFIX,month),
}


def contracts(book):
    rows = [t for t in book["tickets"] if not t["draw"]]
    result = {t["event"]:chain.cc.contract(t) for t in rows}
    assert len(result)==len(rows)==len(set(result.values()))
    return result


def available(representatives,rosters):
    """Charge an outside win only if none of the earlier sources had its terms."""
    reverse = {v:k for k,v in representatives.items()}
    assert len(reverse)==len(representatives)
    raw,paid = set(),set()
    for mapping,eligible in rosters:
        assert eligible<=mapping.keys() and set(mapping.values())<=reverse.keys()
        raw.update(reverse[terms] for terms in mapping.values())
        paid.update(reverse[mapping[k]] for k in eligible)
    return raw,paid


def measure(items,raw,paid,market,grid):
    paths = {t["event"]:chain.mk.fractions(t,market,grid) for t in items}
    assert len(paths)==len(items)
    subset = [t for t in items if t["event"] in raw]
    funded = [t for t in subset if t["event"] in paid]
    current = chain.mk.compute(funded,paths)
    relaxed = chain.mk.compute(subset,paths)
    assert current["peak"]<=relaxed["peak"]+1e-5
    gains,bonus,_ = budget.credits(items,paths)
    _,outside = budget.curves(gains,raw)
    terminal = budget.threshold(outside,0.)
    peak = budget.threshold(outside,bonus)
    assert relaxed["end"]<=terminal["zero_ceiling"]+1e-5 and relaxed["peak"]<=peak["zero_ceiling"]+1e-5
    return dict(total=len(items),eligible=current,unfiltered=relaxed,
                outside_winners=sum(k not in raw for _,_,_,k,_ in gains),
                terminal=terminal,marked=peak)


def verify(book,eligible,old,market,grid):
    """Reconcile native cash and surviving control membership before pooling."""
    groups = dict(chain.cc.groups(book["tickets"]))
    rule.source.early.paired(groups)
    for k,items in groups.items():
        ref = old["accounts"][k]
        ids = {v["event"] for v in ref["accepted"]}
        assert ids<=eligible and len(ids)==ref["trades"]
        assert sum(t["event"] in eligible for t in items)==ref["upper"]["eligible"]
        account = c.allocate([t for t in items if t["event"] in ids],market,grid)
        assert not account["skips"] and account["accepted"]==ref["accepted"]
        assert all(account[f]==ref[f] for f in ("end","max_dd","win","components"))


def evaluate(inputs,daily,ref,gates,closed,monthly,docs,obs,seat):
    raw,_,broad,market,grid = inputs
    base = policy.weeks.recover(raw,broad,daily["added"])
    votes,before,_,core = rule.replay(base,ref["proof"],closed,market,grid,obs,seat)
    rosters = [(contracts(base),core)]
    assert rosters[0][0].keys()==votes.keys()
    for slug,(_,prefix,_) in PINS.items():
        old = docs[slug]
        keys = set(old["route"]["added"])
        assert all(k.startswith(prefix) for k in keys)
        h8 = slug=="calendar-eight"
        source = monthly if h8 else broad
        ids = {k.removeprefix(prefix) for k in keys}
        book,route = rule.source.audit.append(base,source,ids,prefix)
        assert set(route["added"])==keys
        flags = old["proof"] if h8 else old["filtered"]
        assert flags.keys()==keys
        allowed = {k for k,r in flags.items() if r["allowed"] and
                   (r["keep"] if h8 else gates[k.removeprefix(prefix)]["keep"])}
        assert len(allowed)==old["new_eligible"]
        verify(book,core|allowed,old,market,grid)
        for k,v in before.items():
            assert rule.prior.summary(v)==old["accounts"][k]["baseline"]
        rosters.append((contracts(book),core|allowed))
    # The original calendar, then H8, then the remaining broad representatives
    # determine paired control identity only. Original-clock terms are unique.
    month.eight.half.pool.verify_marks(monthly,market,grid)
    source,_ = rule.source.audit.append(base,monthly,set(contracts(monthly)),month.eight.PREFIX)
    reservoir,_ = rule.source.audit.append(source,broad,set(contracts(broad)),"Outside/")
    terms = contracts(reservoir)
    assert set(terms.values())==set(contracts(broad).values())|set(contracts(monthly).values())
    all_ids,eligible = available(terms,rosters)
    groups = dict(chain.cc.groups(reservoir["tickets"]))
    for subset in (terms.keys(),all_ids,eligible):
        rule.source.early.paired({k:[t for t in ts if t["event"] in subset] for k,ts in groups.items()})
    result = {k:measure(items,all_ids,eligible,market,grid) for k,items in groups.items()}
    assert result["all"]["eligible"]["n"]==len(eligible)
    assert result["all"]["unfiltered"]["n"]==len(all_ids)
    for doc in docs.values():
        assert doc["accounts"]["all"]["upper"]["peak"]<=result["all"]["eligible"]["peak"]+1e-5
    return dict(accounts=result,base=len(votes),core_eligible=len(core),
                distinct_added=len(all_ids)-len(votes),distinct_eligible=len(eligible)-len(core),
                extra_memberships=sum(len(d["route"]["added"]) for d in docs.values()))


def main(root):
    out = root/"okx26-mac-supplement-access.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = policy.weeks.watch.prior.baseline()
    banks = {}
    for slug,(sha,_,module) in PINS.items():
        path = p.ROOT/f"exp-spike-mac-{slug}-okx26-20261219-v1"/f"okx26-mac-{slug}.json.gz"
        doc = p.archive(path,sha)
        assert {k:tuple(v) for k,v in doc["windows"].items()}==chain.WINDOWS
        for src in map(Path,[module.__file__,rule.__file__,c.__file__,chain.__file__]):
            assert doc["sources"][src.name]==o.sha(src)
        banks[slug] = doc
    fixed = p.archive(rule.clock.SOURCE,rule.clock.SHA)
    daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    base = p.archive(history.frozen.extra.frozen.SOURCE,history.frozen.extra.frozen.SHA)
    funding = p.archive(policy.shadow.SOURCE,policy.shadow.SHA)
    monthly = p.archive(month.SOURCE,month.SHA)
    for doc in (*banks.values(),fixed,daily,base,funding,monthly):
        assert all(result[k]==doc[k] for k in ("versions","costs","risk"))
    closed = {k:(end,fixed["periods"][k]["contributions"]) for k,(_,end) in rule.source.WINDOWS.items()
              if k!="recent"}
    result.update(windows=chain.WINDOWS,hindsight_only=True,target=budget.TARGET,
                  sources=dict(banks["failed-anchor"]["sources"]))
    result["inputs"].extend([v[0] for v in PINS.values()]+[month.SHA,rule.clock.SHA,policy.weeks.SHA,
                             history.frozen.extra.frozen.SHA,policy.shadow.SHA])
    files = [__file__,month.__file__,reclaim.__file__,weekly.__file__,budget.__file__,chain.cc.__file__,
             chain.mk.__file__,chain.mk.oc.__file__,month.eight.half.pool.__file__,c.__file__]
    result["sources"].update({v.name:o.sha(v) for v in map(Path,files)})
    with tempfile.TemporaryDirectory() as tmp:
        obs,seat = rule.clock.build(Path(tmp)),policy.shadow.seat.build(Path(tmp))
        for name in chain.WINDOWS:
            docs = {k:v["periods"][name] for k,v in banks.items()}
            row = evaluate(start(name),daily["periods"][name],base["periods"][name],
                           funding["periods"][name]["full"]["proof"],closed,monthly["monthly"][name],docs,obs,seat)
            result["periods"][name] = row
            a = row["accounts"]["all"]
            print(name,round(a["eligible"]["peak"],2),round(a["unfiltered"]["peak"],2),
                  a["terminal"]["minimum"],a["marked"]["minimum"],flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
