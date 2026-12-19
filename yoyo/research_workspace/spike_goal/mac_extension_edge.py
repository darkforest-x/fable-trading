"""Admit confirmations that reclaimed their swept H1 edge to the Mac calendar.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_extension_edge <directory>
Use the last strictly prior same-week single-box 1.618 sweep and current
decision mark. Evaluate the raw supply envelope separately after replay.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

from . import mac_extension_middle as middle
from . import mac_supplement_access as pool

rule,policy,month = pool.rule,pool.policy,pool.month
chain,c,o,p = pool.chain,pool.c,pool.o,pool.p
RULE = Path(__file__).with_name("radar")/"MacExtensionEdge.swift"
PREFIX = "ExtensionEdge/"
SUPPLY = "ca8b08036ce344d7045961cefc3c860714534eb9bdd3aefcb64084d159beb620"
MID = "61a873229018a0b02738c0b0991211ac97d294bbc1c9ead6731d1399324bc8b1"


def build(folder):
    bridge = folder/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let rows = try JSONDecoder().decode([MacExtensionEdge].self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(rows.map { $0.eligible }))
""")
    exe = folder/"extension-edge"
    subprocess.run(["swiftc","-O",RULE,bridge,"-o",exe],check=True)
    return exe


def select(rows,links,boxes,market,grid,exe):
    """Bind each frozen wick and edge to its M5 confirmation, excluding next quote."""
    actual = {r["event"]:r for r in rows if not r["draw"]}
    assert actual.keys()==links.keys() and len(actual)==sum(not r["draw"] for r in rows)
    assert {k for k,v in links.items() if v["keep"]}==boxes.keys()
    asks = {}
    for k,b in boxes.items():
        t,q = actual[k],links[k]
        i = t["i"]-1
        assert i>=0 and grid[i]==b["signal"]==q["signal"]==t["time"]-o.FIVE
        assert 0<market[t["symbol"]][0][i]==b["close"]<float("inf")
        assert b["side"]==q["side"]==t["side"] in (-1,1)
        assert b["ready"]<=b["crossing"]-o.QUARTER and q["at"]==b["crossing"]<b["signal"]
        assert 0<b["bottom"]<b["upper"] and set(q["latest"].values())=={b["side"]}
        asks[k] = {f:b[f] for f in ("ready","crossing","side","bottom","upper","close","signal")}
    votes = middle.native.invoke(exe,list(asks.values()))
    proof = {}
    for (k,v),vote in zip(asks.items(),votes):
        edge = v["bottom"] if v["side"]==1 else v["upper"]
        assert vote==(v["side"]*(v["close"]-edge)>=0)
        assert not boxes[k]["keep"] or vote
        proof[k] = dict(v,keep=vote,symbol=actual[k]["symbol"])
    cut = grid[len(grid)//2]
    earlier = [k for k,v in asks.items() if v["signal"]<=cut]
    assert middle.native.invoke(exe,[asks[k] for k in earlier])==[proof[k]["keep"] for k in earlier]
    return proof


def extend(core,broad,monthly,docs,old,ids,market,grid):
    """Restore the five-list universe first, keeping its exact control representatives."""
    contracts = pool.contracts
    month.eight.half.pool.verify_marks(monthly,market,grid)
    plus,_ = rule.source.audit.append(core,monthly,set(contracts(monthly)),month.eight.PREFIX)
    full,_ = rule.source.audit.append(plus,broad,set(contracts(broad)),"Outside/")
    terms,source = contracts(full),contracts(broad)
    raw = [(contracts(core),set())]
    for slug,(_,prefix,_) in pool.PINS.items():
        keys = docs[slug]["route"]["added"]
        assert all(k.startswith(prefix) for k in keys)
        mapping = contracts(monthly) if slug=="calendar-eight" else source
        raw.append(({k:mapping[k.removeprefix(prefix)] for k in keys},set()))
    orig,_ = pool.available(terms,raw)
    extra,_ = pool.available(terms,[({k:source[k] for k in ids},set())])
    assert len(orig)==old["base"]+old["distinct_added"]
    groups = dict(chain.cc.groups(full["tickets"]))
    combined = orig|extra
    for subset in (orig,combined):
        rule.source.early.paired({k:[t for t in ts if t["event"] in subset] for k,ts in groups.items()})
    data = {}
    for k,ts in groups.items():
        prior = [t for t in ts if t["event"] in orig]
        now = [t for t in ts if t["event"] in combined]
        paths = {t["event"]:chain.mk.fractions(t,market,grid) for t in now}
        ref = chain.mk.compute(prior,paths)
        assert ref==old["accounts"][k]["unfiltered"]
        wider = chain.mk.compute(now,paths)
        assert wider["peak"]+1.e-5>=ref["peak"]
        data[k] = dict(previous=ref,expanded=wider)
    return dict(extra=len(extra-orig),overlap=len(extra&orig),accounts=data)


def evaluate(inputs,daily,ref,gates,closed,docs,monthly,old,links,boxes,tools):
    raw,_,broad,market,grid = inputs
    exe,obs,seat = tools
    core = policy.weeks.recover(raw,broad,daily["added"])
    original,before,_,paid = rule.replay(core,ref["proof"],closed,market,grid,obs,seat)
    for k,v in before.items():
        assert rule.prior.summary(v)==docs["failed-anchor"]["accounts"][k]["baseline"]
    policy.shadow.labels(broad,gates)
    proof = select(broad["tickets"],links,boxes,market,grid,exe)
    ids = {k for k,v in proof.items() if v["keep"]}
    wicks = {(proof[k]["symbol"],proof[k]["crossing"]) for k in ids}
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
                   context=proof.get(key.removeprefix(policy.weeks.watch.PREFIX)))
    bound = extend(core,broad,monthly,docs,old,ids,market,grid)
    assert bound["extra"]+bound["overlap"]==len(ids)
    return dict(accounts=after,route=route,proof=proof,eth=eth,broad=len(gates),independent_wicks=len(wicks),
                triggered=len(ids),new_eligible=len(eligible-paid),supply=bound,
                filtered={k:decisions[k] for k in sorted(added)})


def main(root):
    out = root/"okx26-mac-extension-edge.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = policy.weeks.watch.prior.baseline()
    def load(slug,sha):
        return p.archive(p.ROOT/f"exp-spike-mac-{slug}-okx26-20261219-v1"/f"okx26-mac-{slug}.json.gz",sha)
    banks = {slug:load(slug,sha) for slug,(sha,_,_) in pool.PINS.items()}
    previous = load("supplement-access",SUPPLY)
    boxes = load("extension-middle",MID)
    links = p.archive(middle.FILE,middle.SHA)
    fixed = p.archive(rule.clock.SOURCE,rule.clock.SHA)
    daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    base = p.archive(pool.history.frozen.extra.frozen.SOURCE,pool.history.frozen.extra.frozen.SHA)
    funding = p.archive(policy.shadow.SOURCE,policy.shadow.SHA)
    monthly = p.archive(month.SOURCE,month.SHA)
    for doc in (*banks.values(),previous,boxes,links,fixed,daily,base,funding,monthly):
        assert all(result[k]==doc[k] for k in ("versions","costs","risk"))
    for doc,files in ((previous,[pool.__file__,rule.__file__,rule.clock.RULE,policy.shadow.seat.RULE,
                                 rule.source.audit.__file__,chain.mk.__file__,c.__file__]),
                      (boxes,[middle.__file__,middle.side.__file__,middle.side.RULE,middle.native.__file__])):
        assert {k:tuple(v) for k,v in doc["windows"].items()}==chain.WINDOWS
        for src in map(Path,files):
            assert doc["sources"][src.name]==o.sha(src)
    closed = {k:(end,fixed["periods"][k]["contributions"]) for k,(_,end) in rule.source.WINDOWS.items()
              if k!="recent"}
    result.update(windows=chain.WINDOWS,inputs=[*previous["inputs"],SUPPLY,MID,middle.SHA],
                  sources={**previous["sources"],**boxes["sources"]},
                  swift_version=subprocess.check_output(["swiftc","--version"],text=True))
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,RULE,pool.__file__,pool.history.__file__])})
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        tools = build(folder),rule.clock.build(folder),policy.shadow.seat.build(folder)
        for name in chain.WINDOWS:
            docs = {k:v["periods"][name] for k,v in banks.items()}
            row = evaluate(start(name),daily["periods"][name],base["periods"][name],
                           funding["periods"][name]["full"]["proof"],closed,docs,monthly["monthly"][name],
                           previous["periods"][name],links["periods"][name]["proof"],
                           boxes["periods"][name]["proof"],tools)
            result["periods"][name] = row
            a = row["accounts"]["all"]
            print(name,row["triggered"],row["supply"]["extra"],round(a["end"],2),
                  round(a["max_dd"]*100,2),round(row["supply"]["accounts"]["all"]["expanded"]["peak"],2),flush=True)
    result["shared"] = middle.side.peer.overlap(result["periods"])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
