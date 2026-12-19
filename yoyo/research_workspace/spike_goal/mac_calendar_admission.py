"""Verify joint offline Swift admission against fixed M1-M4 Nautilus receipts.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_calendar_admission <directory>
Use the unchanged original signal roster, unlabelled in-window settlements
and completed reference accounts. Shifted clocks inherit source decisions
but compete for independent slots. No signal generation or fills in Swift.
"""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_anchor_miss as saved
from . import mac_prior_funding as ticks
from . import mac_quote_gap as gap
from . import observe as o
from . import peers as p

rule,policy,frozen = saved.rule,saved.policy,saved.frozen
RULE = gap.RULE.with_name("MacCalendarAdmission.swift")
SWIFT = (rule.clock.RULE,policy.shadow.payer.RULE,gap.RULE,RULE)


def build(folder):
    bridge = folder/"main.swift"
    bridge.write_text("""import Foundation
typealias Admission = MacCalendarAdmission
struct Stream: Decodable {
    let shifted: Bool
    let rows: [MacQuoteGap.Update]
}
struct Input: Decodable {
    let slots: Int, complete: Bool
    let sources: [Admission.Source]
    let streams: [String: Stream]
}
struct Output: Encodable {
    let tickets: [String: Admission.Ticket]
    let status: [String: [String: Admission.Status]]
}
let data = FileHandle.standardInput.readDataToEndOfFile()
let input = try JSONDecoder().decode(Input.self, from: data)
var sources = Admission.Signals()
let tickets = Dictionary(uniqueKeysWithValues: input.sources.compactMap {
    sources.observe($0).map { ($0.event, $0) }
})
let outputs = input.streams.mapValues { stream in
    var seats = Admission.Seats(slots: input.slots, shiftedControl: stream.shifted)
    var result = [String: Admission.Status]()
    for row in stream.rows {
        let ticket = row.kind == 1 ? tickets[row.event] : nil
        if let status = seats.observe(row, ticket: ticket) {
            precondition(result[row.event] == nil)
            result[row.event] = status
        }
    }
    precondition(!input.complete || seats.isFlat)
    return result
}
FileHandle.standardOutput.write(try JSONEncoder().encode(Output(tickets: tickets, status: outputs)))
""")
    exe = folder/"calendar-admission"
    subprocess.run(["swiftc","-O",*SWIFT,bridge,"-o",exe],check=True)
    return exe


def run(exe,sources,streams,complete=True):
    packet = dict(slots=c.SLOTS,sources=sources,streams=streams,complete=complete)
    data = json.dumps(packet,allow_nan=False).encode()
    return json.loads(subprocess.check_output([exe],input=data))


def digest(data):
    return sha256(json.dumps(data,sort_keys=True,allow_nan=False,separators=(",",":")).encode()).hexdigest()


def prefix(exe,sources,streams,output,cut):
    """Remove later sources and updates together. Random clocks can precede their source."""
    head = [r for r in sources if r["time"]<=cut]
    clipped = {k:dict(shifted=False,rows=[r for r in v["rows"] if r["time"]<=cut])
               for k,v in streams.items() if not v["shifted"]}
    short = run(exe,head,clipped,False)
    assert short["tickets"]=={k:v for k,v in output["tickets"].items() if v["signal"]<=cut}
    for k,v in clipped.items():
        assert short["status"][k]=={r["event"]:output["status"][k][r["event"]]
                                    for r in v["rows"] if r["kind"]==1}
    return len(short["tickets"])


def verify_sources(tickets,labels,decisions,eligible):
    assert tickets.keys()==labels.keys()==decisions.keys()
    for k,t in tickets.items():
        v = labels[k]
        assert t["event"]==k and all(t.get(f)==v[f] for f in ("symbol","side","signal","settlement","rate"))
        assert t["payer"]==v["keep"]
        assert dict(t["rank"],symbol=t["symbol"],signal=t["signal"])==decisions[k]
    assert {k for k,t in tickets.items() if t["rank"]["allowed"] and t["payer"]}==eligible


def check(items,status,tickets,ref,market,grid,adverse):
    """Use the original reference allocation and its intervals to check rejections too."""
    index = {t["event"]:t for t in items}
    assert len(index)==len(items) and index.keys()==status.keys()
    funded = {k for k,v in status.items() if v=="funded"}
    virtual = {k for k,v in status.items() if v=="virtual"}
    if not adverse:
        assert funded=={v["event"] for v in ref["accepted"]} and virtual==set(ref["virtual"])
    order = frozen.exact.limit.order
    occupants = [index[k] for k in funded|virtual]
    for k,t in index.items():
        held = [v["symbol"] for v in occupants if order(v)<order(t) and t["i"]<v["last"]]
        assert len(held)==len(set(held))<=c.SLOTS
        if not tickets[k]["rank"]["allowed"]:
            expect = "excluded"
        elif t["symbol"] in held:
            expect = "busy"
        elif len(held)==c.SLOTS:
            expect = "full"
        else:
            expect = "funded" if tickets[k]["payer"] else "virtual"
        assert status[k]==expect
    paid = [t for t in items if t["event"] in funded]
    account = c.allocate(paid,market,grid)
    assert not account["skips"] and account["trades"]==len(paid)
    if adverse:
        assert all(account[f]==v for f,v in ref["stress_with_reservation"].items())
    else:
        assert account["accepted"]==ref["accepted"]
        assert all(account[f]==ref[f] for f in saved.miss.FIELDS)
    return dict(counts=dict(Counter(status.values())),status_sha=digest(status),
                receipts_sha=digest(account["accepted"]),account=saved.miss.compact(account))


def compare(book,labels,closed,market,grid,fees,start,known,expanded,obs,seat,exe):
    decisions,accounts,_,eligible = rule.replay(book,labels,closed,market,grid,obs,seat)
    events = ticks.timeline(book["tickets"],market,grid,fees,start)
    events.extend(dict(time=end,kind=2,settled=values) for end,values in closed.values() if end<=grid[-1])
    events.sort(key=lambda v:(v["time"],v["kind"]))
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    groups,streams = {},{}
    for name,items in chain.cc.groups(book["tickets"]):
        a = accounts[name]
        if expanded:
            assert all(known[name][field]==value for field,value in a.items())
        else:
            assert rule.prior.summary(a)==known[name]["baseline"]
        for key,rows in [(name,items),(name+"_stress",chain.cap.downside(items,alt))]:
            groups[key] = rows
            messages = policy.shadow.seat.messages([dict(t,draw=0) for t in rows],set(),grid)
            streams[key] = dict(shifted=name.startswith("random"),rows=messages)
    output = run(exe,events,streams)
    tickets = output["tickets"]
    verify_sources(tickets,labels,decisions,eligible)
    cuts = {int(grid[len(grid)//2])}
    cuts.update(end for end,_ in closed.values() if start<end<grid[-1])
    prefixes = {str(at):prefix(exe,events,streams,output,at) for at in sorted(cuts)}
    checked = {}
    for k,rows in groups.items():
        ref = accounts[k.removesuffix("_stress")]
        status = output["status"][k]
        if k.endswith("_stress"):
            allowed = [t for t in rows if decisions[t["event"]]["allowed"]]
            admitted,_ = policy.shadow.reserve(allowed,eligible,grid,seat)
            assert admitted=={event for event,v in status.items() if v in ("funded","virtual")}
        checked[k] = check(rows,status,tickets,ref,market,grid,k.endswith("_stress"))
    result = dict(signals=len(tickets),eligible=len(eligible),prefixes=prefixes,tickets_sha=digest(tickets),
                  settlements=sum(v["kind"]==1 for v in events),streams=checked)
    eth = rule.archive.ETH
    if eth in tickets:
        paid = next((v for v in accounts["all"]["accepted"] if v["event"]==eth),None)
        quote = next(v["time"] for v in groups["all"] if v["event"]==eth)
        result["eth"] = dict(tickets[eth],quote=quote,net=paid and paid["net"],status=output["status"]["all"][eth])
    return result


def evaluate(inputs,daily,ref,gates,expanded,closed,fees,start,obs,seat,exe):
    raw,_,broad,market,grid = inputs
    base = policy.weeks.recover(raw,broad,daily["added"])
    keys = {k for k,v in expanded["opposite"].items() if v["keep"]}
    full,route = rule.source.audit.append(base,broad,keys,rule.PREFIX)
    assert route==expanded["route"]
    labels = {**ref["proof"],**{k:gates[k.removeprefix(rule.PREFIX)] for k in route["added"]}}
    books = {"calendar":(base,ref["proof"]),"expanded":(full,labels)}
    return {k:compare(book,proof,closed,market,grid,fees,start,expanded["accounts"],k=="expanded",obs,seat,exe)
            for k,(book,proof) in books.items()}


def main(root):
    out = root/"okx26-mac-calendar-admission.json.gz"
    if out.exists():
        raise FileExistsError(out)
    expanded = p.archive(saved.SOURCE,saved.SHA)
    fixed = p.archive(rule.clock.SOURCE,rule.clock.SHA)
    daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    base = p.archive(frozen.extra.frozen.SOURCE,frozen.extra.frozen.SHA)
    funding = p.archive(policy.shadow.SOURCE,policy.shadow.SHA)
    result,start = policy.weeks.watch.prior.baseline()
    old,_,_,fees,rolling = chain.d.load()
    early = p.archive(chain.early.EARLY/"okx26-early-rates.json.gz",chain.early.RATES)["funding"]
    for doc in (expanded,fixed,daily,base,funding,old):
        assert all(result[k]==doc[k] for k in ("versions","risk","costs"))
    for path in map(Path,[rule.__file__,rule.clock.RULE,policy.shadow.seat.RULE,c.__file__]):
        assert expanded["sources"][path.name]==o.sha(path)
    closed = {k:(end,fixed["periods"][k]["contributions"]) for k,(_,end) in rule.source.WINDOWS.items()
              if k!="recent"}
    periods = {}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        obs,seat,exe = rule.clock.build(folder),policy.shadow.seat.build(folder),build(folder)
        for name,(begin,_) in chain.WINDOWS.items():
            rates = early if name in chain.early.history.WINDOWS else rolling["funding"] if name=="recent" else fees
            row = evaluate(start(name),daily["periods"][name],base["periods"][name],
                           funding["periods"][name]["full"]["proof"],expanded["periods"][name],
                           closed,rates,begin,obs,seat,exe)
            periods[name] = row
            print(name,[(k,v["signals"],v["streams"]["all"]["counts"]) for k,v in row.items()],flush=True)
    inputs = [*expanded["inputs"],saved.SHA,rule.clock.SHA,policy.weeks.SHA,frozen.extra.frozen.SHA,
              policy.shadow.SHA,*old["inputs"],chain.early.RATES]
    result.update(windows=chain.WINDOWS,periods=periods,inputs=list(dict.fromkeys(inputs)),
                  swift_version=subprocess.check_output(["swiftc","--version"],text=True),sources=dict(expanded["sources"]))
    files = [__file__,*SWIFT,ticks.__file__,saved.__file__,saved.miss.__file__,policy.shadow.seat.__file__]
    result["sources"].update({v.name:o.sha(v) for v in map(Path,files)})
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
