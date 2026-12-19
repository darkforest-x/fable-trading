"""Supplement the Mac calendar with new records in projected weekly net payoff.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_weekly_payoff <directory>
Current quote and outcomes are not features. A comparison becomes observable
only after a prior economic offer was actually published in this signal week.
"""
from collections import defaultdict
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import mac_anchor_miss as history
from . import mac_swing_pool as archive

rule,policy,day = history.rule,history.policy,archive.day
p,o,c,chain = history.p,history.o,history.c,history.chain
RULE = Path(__file__).with_name("radar")/"MacWeeklyPayoff.swift"
PREFIX = "WeeklyPayoff/"


def build(folder):
    main = folder/"main.swift"
    main.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let rows = try JSONDecoder().decode([MacWeeklyPayoff.Message].self, from: data)
var observer = MacWeeklyPayoff()
let result = rows.compactMap { observer.observe($0) }
FileHandle.standardOutput.write(try JSONEncoder().encode(result))
""")
    exe = folder/"weekly-payoff"
    subprocess.run(["swiftc","-O",day.RULE,RULE,main,"-o",exe],check=True)
    return exe


def ratio(plan):
    """Net two-target potential over a protected full loss at the signal close."""
    a = plan["close"]
    stop,first,target = day.radar.levels(plan,a,0.)
    side = plan["side"]
    cost = plan["marketCost"]
    upside = sum(side*(v-a)-cost*a-v*plan["limitCost"] for v in (first,target))*.5
    downside = side*(a-stop)+cost*(a+stop)
    assert downside>0
    return upside/downside


def select(items,fields,market,grid,exe):
    actual = {t["event"]:t for t in items if not t["draw"]}
    assert actual.keys()==fields.keys() and len(actual)==sum(not t["draw"] for t in items)
    events,history_by_week,proof = [],defaultdict(list),{}
    for k,t in actual.items():
        r = fields[k]
        signal = r["signal"]
        assert t["i"]>0 and signal==grid[t["i"]-1]==t["time"]-o.FIVE
        assert all(t[f]==r[f] for f in ("model","symbol","side"))
        assert market[t["symbol"]][0][t["i"]-1]==r["close"]
        week = day.pace.week_window(signal)["start"]
        plan = day.query(dict(r,t=signal))
        value = ratio(plan)
        history_by_week[week].append((t["time"],value))
        for at,publish in ((signal,False),(t["time"],True)):
            events.append((at,publish,k,dict(time=at,publish=publish,week=week,plan=plan)))
    events.sort()
    for at,publish,k,row in events:
        if publish:
            continue
        previous = max((v for q,v in history_by_week[row["week"]] if q<at),default=None)
        current = ratio(row["plan"])
        proof[k] = dict(signal=at,week=row["week"],prior=previous,ratio=current,
                        keep=previous is not None and current>previous)
    def verify(rows):
        data = json.dumps([r for _,_,_,r in rows],allow_nan=False).encode()
        answers = json.loads(subprocess.check_output([exe],input=data))
        assert answers==[proof[k]["keep"] for _,publish,k,_ in rows if not publish]
    verify(events)
    verify(events[:len(events)//2])
    return proof


def evaluate(inputs,daily,ref,gates,closed,old,fields,tools):
    raw,_,broad,market,grid = inputs
    exe,obs,seat = tools
    core = policy.weeks.recover(raw,broad,daily["added"])
    original,before,_,paid = rule.replay(core,ref["proof"],closed,market,grid,obs,seat)
    for k,v in before.items():
        assert rule.prior.summary(v)==old["accounts"][k]["baseline"]
    policy.shadow.labels(broad,gates)
    proof = select(broad["tickets"],fields,market,grid,exe)
    ids = {k for k,v in proof.items() if v["keep"]}
    full,route = rule.source.audit.append(core,broad,ids,PREFIX)
    added = set(route["added"])
    labels = dict(ref["proof"])
    for k in sorted(added):
        source = k.removeprefix(PREFIX)
        assert source in ids and k not in labels and proof[source]["signal"]==gates[source]["signal"]
        labels[k] = gates[source]
    decisions,after,groups,eligible = rule.replay(full,labels,closed,market,grid,obs,seat)
    assert all(decisions[k]==v for k,v in original.items()) and eligible-added==paid
    rule.source.early.paired({k:[r for r in ts if r["event"] in eligible] for k,ts in groups.items()})
    for k,v in after.items():
        v.update(effect=chain.effect(before[k],v,added),baseline=rule.prior.summary(before[k]),
                 upper=rule.capacity(groups[k],eligible,v,market,grid),candidates=len(groups[k]))
    eth = {}
    key = rule.archive.ETH
    if key in original:
        eth = dict(before=rule.archive.eth_case(ref,before["all"]),after=rule.archive.eth_case(ref,after["all"]),
                   prior=proof.get(key.removeprefix(policy.weeks.watch.PREFIX)))
    return dict(accounts=after,route=route,proof=proof,eth=eth,broad=len(gates),
                referenced=sum(v["prior"] is not None for v in proof.values()),
                triggered=len(ids),new_eligible=len(eligible-paid),
                filtered={k:decisions[k] for k in sorted(added)})


def main(root):
    out = root/"okx26-mac-weekly-payoff.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(history.SOURCE,history.SHA)
    fixed = p.archive(rule.clock.SOURCE,rule.clock.SHA)
    daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    base = p.archive(history.frozen.extra.frozen.SOURCE,history.frozen.extra.frozen.SHA)
    funding = p.archive(policy.shadow.SOURCE,policy.shadow.SHA)
    result,start = policy.weeks.watch.prior.baseline()
    meta = p.archive(archive.SOURCE,archive.DIGEST)
    for doc in (old,fixed,daily,base,funding,meta):
        assert all(result[k]==doc[k] for k in ("versions","risk","costs"))
    assert {k:tuple(v) for k,v in old["windows"].items()}==chain.WINDOWS
    for path in map(Path,[rule.__file__,rule.clock.RULE,rule.prior.__file__,
                          policy.shadow.seat.RULE,c.__file__,rule.source.audit.__file__,chain.__file__]):
        assert old["sources"][path.name]==o.sha(path)
    for path in map(Path,[day.__file__,archive.fields.__file__,day.pace.__file__]):
        assert meta["sources"][path.name]==o.sha(path)
    closed = {n:(end,fixed["periods"][n]["contributions"]) for n,(_,end) in rule.source.WINDOWS.items()
              if n!="recent"}
    result.update(windows=chain.WINDOWS,inputs=[*old["inputs"],history.SHA,archive.DIGEST],sources=dict(old["sources"]),
                  swift_version=subprocess.check_output(["swiftc","--version"],text=True))
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,RULE,history.__file__,
        archive.__file__,archive.fields.__file__,day.__file__,day.RULE,day.pace.__file__,day.radar.__file__])})
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        tools = build(folder),rule.clock.build(folder),policy.shadow.seat.build(folder)
        for name in chain.WINDOWS:
            row = evaluate(start(name),daily["periods"][name],base["periods"][name],
                           funding["periods"][name]["full"]["proof"],closed,old["periods"][name],
                           meta["periods"][name]["proof"],tools)
            result["periods"][name] = row
            a = row["accounts"]["all"]
            print(name,row["triggered"],len(row["route"]["added"]),a["effect"]["added"],
                  round(a["end"],2),round(a["max_dd"]*100,2),round(a["upper"]["peak"],2),flush=True)
    result["shared"] = day.peer.overlap(result["periods"])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
