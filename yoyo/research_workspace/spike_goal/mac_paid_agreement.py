"""Compare the union of 27 Mac paid rosters with same-quote corroboration.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_paid_agreement <directory>
Offline replay of frozen authorizations, not a live signal feed. Collapse
only identical economic contracts. The representative and matched controls
come from the broad six-clock archive. Never feed hindsight results to Swift.
"""
from collections import Counter, defaultdict
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import after_m1 as chain
from . import capital as c
from . import mac_add_half_capital as identities
from . import mac_backward_capacity as early
from . import mac_switch_ceiling as bank
from . import observe as o
from . import peers as p

RULE = Path(__file__).with_name("radar")/"MacPaidAgreement.swift"
SOURCE = p.ROOT/"exp-spike-mac-switch-ceiling-okx26-20261219-v1"/"okx26-mac-switch-ceiling.json.gz"
SHA = "a0f1b5cfdd3c08af383a85262c037be822738e70820bba7017953414c9e4d5a6"
exact = bank.access.exact


def build(tmp):
    bridge = tmp/"main.swift"
    bridge.write_text("""import Foundation
typealias Vote = MacPaidAgreement
let data = FileHandle.standardInput.readDataToEndOfFile()
let input = try JSONDecoder().decode([[Vote.Ballot]].self, from: data)
var observer = Vote()
var counts = [String: Int]()
for batch in input {
    for v in observer.observe(batch) {
        precondition(counts[v.event] == nil)
        precondition(v.corroborated == (v.count >= 2))
        counts[v.event] = v.count
    }
}
FileHandle.standardOutput.write(try JSONEncoder().encode(counts))
""")
    exe = tmp/"agreement"
    subprocess.run(["swiftc","-O",RULE,bridge,"-o",exe],check=True)
    return exe


def confirm(exe,ballots):
    by_time,voters = defaultdict(list),defaultdict(set)
    for row in ballots:
        by_time[row["time"]].append(row)
        voters[row["event"]].add(row["policy"])
    batches = [by_time[k] for k in sorted(by_time)]
    def invoke(rows):
        data = json.dumps(rows,allow_nan=False).encode()
        return json.loads(subprocess.check_output([exe],input=data))
    counts = invoke(batches)
    assert counts=={k:len(v) for k,v in voters.items()}
    prefix = batches[:len(batches)//2]
    assert invoke(prefix)=={v["event"]:counts[v["event"]] for b in prefix for v in b}
    return counts


def representatives(actual):
    contracts = {chain.cc.contract(t):t["event"] for t in actual}
    assert len(contracts)==len(actual)==len(set(contracts.values()))
    return contracts


def collect(policies,references,market,grid):
    wide = policies["broad"][0]["all"]
    index = representatives(wide)
    ballots,aliases,eth = [],{},{}
    for name,(groups,accounts) in policies.items():
        items = groups["all"]
        before = accounts["all"]
        baseline = references["all"]["fixed"][name]
        assert all(before[k]==baseline[k] for k in ("end","trades","max_dd"))
        paid,account = bank.paid(items,before,market,grid)
        assert float(account["sampled_equity"].max())==baseline["peak"]
        if id(items) not in aliases:
            keys = {t["event"]:index[chain.cc.contract(t)] for t in items}
            assert len(keys)==len(items)==len(set(keys.values()))
            delta = identities.audit(dict(tickets=wide),dict(tickets=items),{},keys)
            aliases[id(items)] = keys,len(delta)
        mapping,_ = aliases[id(items)]
        for t in paid:
            k = mapping[t["event"]]
            ballots.append(dict(event=k,time=t["time"],policy=name))
            if t["symbol"]=="ETH-USDT-SWAP" and t["model"]=="M2-A" and t["time"]==1797469800000:
                eth.setdefault(k,[]).append(name)
    return ballots,eth,sum(n for _,n in aliases.values())


def chronological(groups,counts,alt,market,grid):
    """Control clocks inherit only source eligibility and allocate from scratch."""
    results = {}
    for label,rows in groups.items():
        selected = [t for t in rows if t["event"] in counts]
        shared = [t for t in selected if counts[t["event"]]>1]
        single = chain.fv.value(selected,alt,market,grid)
        common = chain.fv.value(shared,alt,market,grid)
        results[label] = dict(union=single,shared=common)
    return results


def ceilings(rows,counts,market,grid,real):
    """Maximize terminal wealth and bound marked peaks only after causal allocation."""
    selected = [t for t in rows if t["event"] in counts]
    common = [t for t in selected if counts[t["event"]]>1]
    paths = {t["event"]:(exact.limit.hull.signed(t,market,grid),exact.limit.rank.exposure(t,market))
             for t in selected}
    positive = {k:np.maximum(v[0],0.)+1.e-12 for k,v in paths.items()}
    result = {}
    for k,items in (("union",selected),("shared",common)):
        best = bank.access.terminal(items,paths,market,grid,real)
        best.pop("weekly",None)
        limit = chain.mk.compute(items,positive)
        assert best["end"]<=limit["end"]+1.e-5<=limit["peak"]+2.e-5
        result[k] = dict(terminal=best,peak_upper=limit["peak"])
    assert result["shared"]["terminal"]["end"]<=result["union"]["terminal"]["end"]+1.e-5
    return result


def evaluate(inputs,docs,raw,closed,obs,seat,exe,previous):
    roster = bank.policies(inputs,docs,raw,closed,obs,seat)
    broad,market,grid = inputs[2:]
    messages,eth,roundoff = collect(roster,previous,market,grid)
    counts = confirm(exe,messages)
    assert sum(counts.values())==len(messages)
    groups = roster["broad"][0]
    alt = {chain.cap.key(t):t for t in broad["alternative"]}
    for level in (1,2):
        early.paired({k:[t for t in ts if counts.get(t["event"],0)>=level] for k,ts in groups.items()})
    scheduled = chronological(groups,counts,alt,market,grid)
    # Every original wide allocation is included. Removing only rejected
    # quotes cannot change the wide clock; shifted clocks need not match.
    base = scheduled["all"]["union"]
    assert base["accepted"]==raw["all"]["accepted"] and base["end"]==raw["all"]["end"]
    shared = scheduled["all"]["shared"]
    assert base["candidates"]==len(counts)
    assert shared["candidates"]==sum(v>1 for v in counts.values())
    for k,names in eth.items():
        assert counts[k]==len(names)
        eth[k] = dict(policies=names)
        for arm,record in scheduled["all"].items():
            trade = next((q for q in record["accepted"] if q["event"]==k),None)
            status = "paid" if trade else dict(record["skips"]).get(k,"filtered")
            eth[k][arm] = dict(status=status,net=trade and trade["net"])
    result = {}
    for label,accounts in scheduled.items():
        future = ceilings(groups[label],counts,market,grid,label in ("all","matched"))
        for arm,record in accounts.items():
            assert record["end"]<=future[arm]["terminal"]["end"]+1.e-5
            assert record["highest"]<=future[arm]["peak_upper"]+1.e-5
        result[label] = dict(chronological={k:early.summary(v) for k,v in accounts.items()},hindsight_only=future)
    return dict(accounts=result,eth=eth,votes=len(messages),roundoff=roundoff,
                counts=dict(Counter(counts.values())),wide=len(groups["all"]))


def main(root):
    out = root/"okx26-mac-paid-agreement.json.gz"
    if out.exists():
        raise FileExistsError(out)
    policy = bank.policy
    result,start = policy.weeks.watch.prior.baseline()
    day = policy.shadow.payer.source.day
    original = p.archive(day.m.M5,day.pool.LEDGER)
    before = p.archive(SOURCE,SHA)
    assert before["sources"][Path(bank.__file__).name]==o.sha(Path(bank.__file__))
    assert all(result[k]==original[k]==before[k] for k in ("versions","costs","risk"))
    docs = {}
    for key,sha in bank.PINS.items():
        path = p.ROOT/f"exp-spike-mac-{key}-okx26-20261219-v1"/f"okx26-mac-{key}.json.gz"
        raw = p.archive(path,sha)
        assert sha in before["inputs"] and all(result[k]==raw[k] for k in ("versions","costs","risk"))
        docs[key] = raw["periods"] if key not in bank.WIDE else {
            n:dict(accounts=v["accounts"]) for n,v in raw["periods"].items()}
    fixed = docs["watch-coin"]
    closed = {n:(end,fixed[n]["contributions"]) for n,(_,end) in bank.rule.source.WINDOWS.items() if n!="recent"}
    files = [__file__,RULE,bank.__file__,identities.__file__,identities.add.union.prior.__file__,early.__file__,
             chain.mk.__file__,chain.mk.oc.__file__,bank.access.__file__,exact.__file__,exact.limit.hull.__file__,
             exact.limit.rank.__file__,chain.cc.__file__,chain.fv.__file__,c.__file__]
    result.update(windows=chain.WINDOWS,inputs=[*before["inputs"],SHA],sources=dict(before["sources"]),
                  swift_version=subprocess.check_output(["swiftc","--version"],text=True))
    result["sources"].update({f.name:o.sha(f) for f in map(Path,files)})
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        obs,seat,exe = bank.rule.clock.build(folder),policy.shadow.seat.build(folder),build(folder)
        for name in chain.WINDOWS:
            data = {k:v[name] for k,v in docs.items()}
            row = evaluate(start(name),data,original["periods"][name]["accounts"],closed,obs,seat,exe,
                           before["periods"][name]["accounts"])
            result["periods"][name] = row
            a = row["accounts"]["all"]
            print(name,[(k,v["candidates"],round(v["end"],2),round(a["hindsight_only"][k]["peak_upper"],2))
                        for k,v in a["chronological"].items()],flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
