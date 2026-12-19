"""Add V3 plans after a close through and back across same-side V4.2 protection.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_stop_reclaim <directory>
The published stop is a price reference. No assumption that the parent
actually received funds, stopped out, or was still active at confirmation.
"""
from collections import defaultdict
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import mac_anchor_miss as history

rule,policy,anchor = history.rule,history.policy,history.rule.anchor
p,o,c,chain = history.p,history.o,history.c,history.chain
RULE = Path(__file__).with_name("radar")/"MacStopReclaim.swift"
PREFIX = "ReclaimedStop/"


def build(folder):
    main = folder/"main.swift"
    main.write_text("""import Foundation
struct Batch: Decodable {
    let side, quote: Int
    let stop: Double
    let closes: [Double]
}
let data = FileHandle.standardInput.readDataToEndOfFile()
let batches = try JSONDecoder().decode([Batch].self, from: data)
let answers = batches.map { b in
    var observer = MacStopReclaim(quote: b.quote, side: b.side, stop: b.stop)
    return b.closes.enumerated().map { i, close in
        observer.observe(time: b.quote + (i + 1) * 300_000, close: close)
    }
}
FileHandle.standardOutput.write(try JSONEncoder().encode(answers))
""")
    exe = folder/"reclaimed"
    subprocess.run(["swiftc","-O",RULE,main,"-o",exe],check=True)
    return exe


def select(tickets,market,grid,watch,exe):
    """Consume only 5m closes in (last same-side quote, V3 signal] for each query."""
    real = {t["event"]:t for t in tickets if not t["draw"]}
    assert len(real)==sum(not t["draw"] for t in tickets)
    parents = anchor.verify(anchor.messages(real.values(),grid),watch)
    children = defaultdict(list)
    for key,parent in parents.items():
        if parent:
            children[parent].append(key)
    batches = []
    for parent,keys in children.items():
        q = real[parent]
        i,j = q["i"],max(real[k]["i"]-1 for k in keys)
        assert i<j and int(grid[i])==q["time"] and q["side"]*(q["price"]-q["stop"])>0
        assert all(int(grid[z])-int(grid[z-1])==o.FIVE for z in range(i+1,j+1))
        values = list(map(float,market[q["symbol"]][0][i+1:j+1]))
        assert len(values)==j-i
        batches.append(dict(quote=q["time"],side=q["side"],stop=q["stop"],closes=values))
    def invoke(rows):
        return json.loads(subprocess.check_output([exe],input=json.dumps(rows,allow_nan=False).encode()))
    answers = invoke(batches)
    cuts = [dict(b,closes=b["closes"][:len(b["closes"])//2]) for b in batches]
    assert len(answers)==len(children)
    assert invoke(cuts)==[v[:len(v)//2] for v in answers]
    proof = {}
    for (parent,keys),b,result in zip(children.items(),batches,answers):
        assert len(result)==len(b["closes"])
        q = real[parent]
        for k in keys:
            t = real[k]
            at = t["i"]-1
            assert t["symbol"]==q["symbol"] and t["side"]==q["side"]
            assert q["time"]<int(grid[at])==t["time"]-o.FIVE
            close = market[t["symbol"]][0]
            signed = lambda j:q["side"]*(close[j]-q["stop"])
            cross = next((j for j in range(q["i"]+1,at) if signed(j)<0),None)
            keep = result[at-q["i"]-1]
            assert keep==bool(cross is not None and signed(at)>0)
            proof[k] = dict(parent=parent,side=t["side"],quote=q["time"],stop=q["stop"],
                            breach=int(grid[cross]) if cross is not None else None,
                            signal=int(grid[at]),close=float(close[at]),keep=keep)
    return proof


def evaluate(inputs,daily,ref,gates,closed,old,tools):
    raw,_,broad,market,grid = inputs
    watch,exe,obs,seat = tools
    core = policy.weeks.recover(raw,broad,daily["added"])
    original,before,_,paid = rule.replay(core,ref["proof"],closed,market,grid,obs,seat)
    for k,v in before.items():
        assert rule.prior.summary(v)==old["accounts"][k]["baseline"]
    policy.shadow.labels(broad,gates)
    proof = select(broad["tickets"],market,grid,watch,exe)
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
                breached=sum(v["breach"] is not None for v in proof.values()),
                triggered=len(ids),new_eligible=len(eligible-paid),
                filtered={k:decisions[k] for k in sorted(added)})


def main(root):
    out = root/"okx26-mac-stop-reclaim.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(history.SOURCE,history.SHA)
    fixed = p.archive(rule.clock.SOURCE,rule.clock.SHA)
    daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    base = p.archive(history.frozen.extra.frozen.SOURCE,history.frozen.extra.frozen.SHA)
    funding = p.archive(policy.shadow.SOURCE,policy.shadow.SHA)
    result,start = policy.weeks.watch.prior.baseline()
    for doc in (old,fixed,daily,base,funding):
        assert all(result[k]==doc[k] for k in ("versions","risk","costs"))
    assert {k:tuple(v) for k,v in old["windows"].items()}==chain.WINDOWS
    for path in map(Path,[rule.__file__,rule.clock.RULE,anchor.RULE,anchor.__file__,rule.prior.__file__,
                          policy.shadow.seat.RULE,c.__file__,rule.source.audit.__file__,chain.__file__]):
        assert old["sources"][path.name]==o.sha(path)
    closed = {n:(end,fixed["periods"][n]["contributions"]) for n,(_,end) in rule.source.WINDOWS.items()
              if n!="recent"}
    result.update(windows=chain.WINDOWS,inputs=[*old["inputs"],history.SHA],sources=dict(old["sources"]),
                  swift_version=subprocess.check_output(["swiftc","--version"],text=True))
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,RULE,history.__file__])})
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        tools = anchor.build(folder),build(folder),rule.clock.build(folder),policy.shadow.seat.build(folder)
        for name in chain.WINDOWS:
            row = evaluate(start(name),daily["periods"][name],base["periods"][name],
                           funding["periods"][name]["full"]["proof"],closed,old["periods"][name],tools)
            result["periods"][name] = row
            a = row["accounts"]["all"]
            print(name,row["triggered"],len(row["route"]["added"]),a["effect"]["added"],
                  round(a["end"],2),round(a["max_dd"]*100,2),round(a["upper"]["peak"],2),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
