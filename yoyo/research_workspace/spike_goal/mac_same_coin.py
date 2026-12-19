"""Use a still-live earlier same-coin plan as a direction check before admission.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_same_coin <directory>
Listen to every independently priced plan, including those never funded. Retire
on the final leg. No requirement for a past first payment. Core membership is
used for after-the-fact displacement accounting only.
"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_day_room as day
from . import mac_open_votes as votes
from . import mac_preserve_core as prev
from . import mac_runner_cost as runner
from . import observe as o
from . import peers as p

RULE = Path(__file__).with_name("radar")/"MacSameCoin.swift"


def build(tmp):
    bridge = tmp/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let events = try JSONDecoder().decode([MacSameCoin.Update].self, from: data)
var book = MacSameCoin()
let answers = events.compactMap { book.observe($0) }
FileHandle.standardOutput.write(try JSONEncoder().encode(answers))
""")
    exe = tmp/"same"
    subprocess.run(["swiftc","-O",str(RULE),str(votes.RULE),str(bridge),"-o",str(exe)],check=True)
    return exe


def replay(rows,exe):
    """Only earlier quotes still active at confirmation may contribute."""
    live,proof = {},{}
    for r in rows:
        k,s = r["event"],r["symbol"]
        if r["kind"]==0:
            assert live.pop(k)["symbol"]==s
        elif r["kind"]==2:
            assert k not in live
            live[k] = r
        else:
            assert r["kind"]==1 and k not in proof
            earlier = (v for v in live.values() if v["symbol"]==s)
            v = min(earlier,key=lambda x:(-x["time"],-x["score"],x["event"]),default=None)
            assert v is None or v["time"]<r["time"]
            proof[k] = dict(signal=r["time"],side=r["side"],source=v["event"] if v else "",
                            keep=v is not None and v["side"]==r["side"])
    expected = [[v["source"],str(int(v["keep"]))] for v in proof.values()]
    assert json.loads(subprocess.check_output([exe],input=json.dumps(rows).encode()))==expected
    return proof


def evaluate(name,inputs,old,exe):
    book,ref,market,grid = inputs
    events = votes.messages([t for t in book["tickets"] if not t["draw"]],grid)
    proof = replay(events,exe)
    cut = grid[len(grid)//2]
    prefix = replay([r for r in events if r["time"]<=cut],exe)
    assert prefix=={k:v for k,v in proof.items() if v["signal"]<=cut}
    assert len(proof)==ref["all"]["candidates"]
    result = day.peer.audit(name,book,ref,market,grid,proof)
    day.stopped.classify(book,ref,result)
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    other = [alt.get(chain.cap.key(t),t) for t in book["tickets"]]
    stress = replay(votes.messages([t for t in other if not t["draw"]],grid),exe)
    assert stress.keys()==proof.keys()
    changed = sorted(k for k in proof if proof[k]["keep"]!=stress[k]["keep"])
    if changed:
        subset = [t for t in other if stress[t["event"]]["keep"]]
        result["alternate"] = {k:c.allocate(g,market,grid) for k,g in chain.cc.groups(subset)}
    core = set(old["mapping"].values())
    assert core<=proof.keys() and not old["absent"]
    for label,items in chain.cc.groups(book["tickets"]):
        actual = result["accounts"][label]
        selected = [t for t in items if proof[t["event"]]["keep"]]
        first = runner.audit(selected,actual)
        actual["first"] = first["partial"]["n"]+first["groups"]["equal_target"]["n"]
        actual["second"] = first["groups"]["target"]["n"]
        actual["core"] = sum(r["event"] in core for r in actual["accepted"])
    if name=="recent":
        k = old["eth"]["event"]
        actual = result["accounts"]["all"]
        result["eth"] = dict(proof[k],status=dict(actual["skips"]).get(k,"paid" if proof[k]["keep"] else "filtered"),
            net=next((r["net"] for r in actual["accepted"] if r["event"]==k),None))
    return dict(result,changed=changed,clipped=len(prefix),none=sum(not v["source"] for v in proof.values()),
                core_kept=sum(proof[k]["keep"] for k in core),core_total=len(core))


def main(root):
    out = root/"okx26-mac-same-coin.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,_ = day.m.restore(day.pool.LEDGER)
    old = p.archive(prev.SOURCE,prev.DIGEST)
    assert all(result[k]==old[k] for k in ("versions","risk","costs"))
    assert {k:tuple(v) for k,v in old["windows"].items()}==chain.WINDOWS
    result.update(windows=chain.WINDOWS,swift_version=subprocess.check_output(["swiftc","--version"],text=True))
    result["inputs"].append(prev.DIGEST)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,RULE,votes.__file__,votes.RULE,
        votes.prior.__file__,prev.__file__,runner.__file__,day.__file__,day.peer.__file__,day.peer.q.__file__,
        day.stopped.__file__,day.stopped.blocks.__file__,day.m.five.stats.__file__,chain.__file__,c.__file__])})
    with tempfile.TemporaryDirectory() as tmp:
        exe = build(Path(tmp))
        for name in chain.WINDOWS:
            result["periods"][name] = evaluate(name,start(name),old["periods"][name],exe)
    result["shared"] = day.peer.overlap(result["periods"])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
