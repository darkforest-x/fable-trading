"""Observe seat availability one close before the unmodified Mac quotation.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_quote_gap <directory>
Reconcile actual and matched Swift decisions with the frozen receipt books.
Only publication and release messages reach the observer. Eligibility and
payment outcomes are applied afterwards for accounting, never for priority.
"""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_anchor_miss as expansion
from . import mac_higher_anchor as high
from . import observe as o
from . import peers as p

RULE = Path(__file__).with_name("radar")/"MacQuoteGap.swift"
SOURCE = p.ROOT/"exp-spike-mac-higher-anchor-okx26-20261219-v1"/"okx26-mac-higher-anchor.json.gz"
SHA = "23fcd25350abcb87197d23a35d31a0015b04710f5284f78dee5583e59baab5ce"
rule,policy,frozen = high.rule,high.policy,high.frozen


def build(tmp):
    bridge = tmp/"main.swift"
    bridge.write_text("""import Foundation
struct Input: Decodable {
    let slots: Int, complete: Bool, rows: [MacQuoteGap.Update]
}
let data = FileHandle.standardInput.readDataToEndOfFile()
let input = try JSONDecoder().decode(Input.self, from: data)
var gap = MacQuoteGap(slots: input.slots)
let answers = input.rows.compactMap { gap.observe($0) }
precondition(!input.complete || gap.isFlat)
FileHandle.standardOutput.write(try JSONEncoder().encode(answers))
""")
    exe = tmp/"gap"
    subprocess.run(["swiftc","-O",str(RULE),str(bridge),"-o",str(exe)],check=True)
    return exe


def stream(items,grid,exe):
    """The stream has no signal requests, cash, stop levels, payout or future timestamps."""
    data = policy.shadow.seat.messages([dict(t,draw=0) for t in items],set(),grid)
    def run(rows,complete):
        packet = json.dumps(dict(rows=rows,slots=c.SLOTS,complete=complete),allow_nan=False).encode()
        return json.loads(subprocess.check_output([exe],input=packet))
    rows = run(data,True)
    middle = len(data)//2
    assert rows[:sum(q["kind"] for q in data[:middle])]==run(data[:middle],False)
    assert [v["event"] for v in rows]==[v["event"] for v in data if v["kind"]]
    return {v["event"]:v for v in rows}


def count(rows):
    """Keep the previous status separate from admissions in the very next batch."""
    return dict(offers=len(rows),prior_free=sum(v["previous"]=="free" for v in rows),
                took=sum(v["current"]=="free" for v in rows),
                lost=sum(v["previous"]=="free" and v["current"]!="free" for v in rows),
                gained=sum(v["previous"]!="free" and v["current"]=="free" for v in rows),
                outcomes=dict(Counter("/".join(v[k] for k in ("previous","opening","current")) for v in rows)))


def verify(items,proof,ref,eligible):
    """Independent interval check using actual original slot occupants, including virtuals."""
    paid = {v["event"] for v in ref["accepted"]}
    virtual = set(ref["virtual"])
    ids = paid|virtual
    by_id = {t["event"]:t for t in items}
    assert ids<=by_id.keys()==proof.keys() and not paid&virtual and paid==ids&eligible
    assert {k for k,r in proof.items() if r["current"]=="free"}==ids
    intervals = [by_id[k] for k in ids]
    order = frozen.exact.limit.order
    for k,r in proof.items():
        t = by_id[k]
        at = t["i"]
        previous = [v for v in intervals if v["i"]<at<=v["last"]]
        opening = [v for v in previous if at<v["last"]]
        current = opening+[v for v in intervals if at==v["i"] and order(v)<order(t)]
        def state(held):
            assert len(held)==len({u["symbol"] for u in held})<=c.SLOTS
            return "busy" if any(v["symbol"]==t["symbol"] for v in held) else (
                    "full" if len(held)==c.SLOTS else "free")
        assert [r[f] for f in ("previous","opening","current")]==list(map(state,(previous,opening,current)))
        assert r["held"]==sorted(v["event"] for v in current)
        if r["previous"]=="free" and r["current"]!="free":
            assert r["opening"]=="free" and len(current)>len(opening)
    ready = [v for k,v in proof.items() if k in eligible]
    v3 = [v for v in ready if "V3" in v["event"].split("/")]
    summary = dict(total=count(list(proof.values())),eligible=count(ready),v3=count(v3))
    assert summary["eligible"]["took"]==len(paid)
    for row in summary.values():
        assert row["prior_free"]+row["gained"]-row["lost"]==row["took"]
    event = rule.archive.ETH
    if event in proof:
        summary["eth"] = dict(proof[event],eligible=event in eligible,paid=event in paid,
                              virtual_held=sorted(virtual.intersection(proof[event]["held"])))
    return summary


def evaluate(inputs,daily,ref,gates,expanded,higher,closed,obs,seat,exe):
    raw,_,broad,market,grid = inputs
    base = policy.weeks.recover(raw,broad,daily["added"])
    add = {k for k,v in expanded["opposite"].items() if v["keep"]}
    larger,route = rule.source.audit.append(base,broad,add,rule.PREFIX)
    assert route==expanded["route"]
    labels = {**ref["proof"],**{k:gates[k.removeprefix(rule.PREFIX)] for k in route["added"]}}
    union,full,_ = high.pool.merge(base,broad,ref["proof"],gates)
    keep = {k for k in full if higher["observed"][higher["aligned"].get(k,k)]["keep"]}
    smaller = rule.source.pc.subset(union,keep)
    cases = dict(calendar=(base,ref["proof"]),expanded=(larger,labels),
                 higher=(smaller,{k:v for k,v in full.items() if k in keep}))
    results = {}
    for name,(book,signals) in cases.items():
        _,accounts,groups,eligible = rule.replay(book,signals,closed,market,grid,obs,seat)
        results[name] = {}
        for k,ts in groups.items():
            a = accounts[k]
            known = (higher if name=="higher" else expanded)["accounts"][k]
            if name=="calendar":
                assert rule.prior.summary(a)==known["baseline"]
            else:
                assert all(known[field]==v for field,v in a.items())
            proof = stream(ts,grid,exe)
            row = verify(ts,proof,a,eligible)
            results[name][k] = dict(row,original=rule.prior.summary(a))
    return results


def main(root):
    out = root/"okx26-mac-quote-gap.json.gz"
    if out.exists():
        raise FileExistsError(out)
    higher = p.archive(SOURCE,SHA)
    expanded = p.archive(expansion.SOURCE,expansion.SHA)
    fixed = p.archive(rule.clock.SOURCE,rule.clock.SHA)
    daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    base = p.archive(frozen.extra.frozen.SOURCE,frozen.extra.frozen.SHA)
    funding = p.archive(policy.shadow.SOURCE,policy.shadow.SHA)
    result,start = policy.weeks.watch.prior.baseline()
    for doc in (higher,expanded,fixed,daily,base,funding):
        assert all(result[k]==doc[k] for k in ("versions","risk","costs"))
    for path in map(Path,[rule.__file__,rule.clock.RULE,policy.shadow.seat.RULE,c.__file__]):
        assert higher["sources"][path.name]==o.sha(path)
    closed = {k:(end,fixed["periods"][k]["contributions"]) for k,(_,end) in rule.source.WINDOWS.items()
              if k!="recent"}
    periods = {}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        obs,seat,exe = rule.clock.build(folder),policy.shadow.seat.build(folder),build(folder)
        for name in chain.WINDOWS:
            row = evaluate(start(name),daily["periods"][name],base["periods"][name],
                           funding["periods"][name]["full"]["proof"],expanded["periods"][name],
                           higher["periods"][name],closed,obs,seat,exe)
            periods[name] = row
            print(name,[(k,v["all"]["v3"]["lost"],v["all"]["v3"]["gained"]) for k,v in row.items()],flush=True)
    result.update(windows=chain.WINDOWS,periods=periods,inputs=[*higher["inputs"],SHA,expansion.SHA],
                  swift_version=subprocess.check_output(["swiftc","--version"],text=True),sources=dict(higher["sources"]))
    files = [__file__,RULE,expansion.__file__,high.__file__,policy.shadow.seat.__file__]
    result["sources"].update({v.name:o.sha(v) for v in map(Path,files)})
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
