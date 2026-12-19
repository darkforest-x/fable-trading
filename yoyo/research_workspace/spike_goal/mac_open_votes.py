"""Causal peer votes from previous, still-open, individually priced Mac orders.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_open_votes <directory>
The last actual quote on each other coin votes until its last leg is closed.
Observe all eligible proposals, not only the small subset granted a seat.
"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_day_room as day
from . import mac_peer_marks as prior
from . import observe as o

RULE = Path(__file__).with_name("radar")/"MacOpenVotes.swift"


def build(folder):
    bridge = folder/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let events = try JSONDecoder().decode([MacOpenVotes.Update].self, from: data)
var watcher = MacOpenVotes()
let choices = events.compactMap { watcher.observe($0) }
FileHandle.standardOutput.write(try JSONEncoder().encode(choices))
""")
    exe = folder/"open"
    subprocess.run(["swiftc","-O",str(RULE),str(bridge),"-o",str(exe)],check=True)
    return exe


def messages(items,grid):
    """Only symbol, side and score become visible at a delayed M5 quote. No end time."""
    rows = []
    symbols = {t["event"]:t["symbol"] for t in items}
    for i,kind,k,v in prior.messages(items,grid):
        row = dict(time=int(grid[i]),event=k,kind=kind,symbol=symbols[k])
        if v is not None:
            row.update(side=v["side"])
        if kind==2:
            row.update(score=v["score"])
        rows.append(row)
    return sorted(rows,key=lambda r:(r["time"],r["kind"],r["event"]))


def vote(live,q):
    """Latest still-open earlier order per peer, score descending then event ascending."""
    chosen = {}
    for t in sorted(live.values(),key=lambda e:(-e["time"],-e["score"],e["event"])):
        assert t["time"]<q["time"]
        if t["symbol"]!=q["symbol"]:
            chosen.setdefault(t["symbol"],t)
    up = sum(v["side"]==1 for v in chosen.values())
    down = len(chosen)-up
    return dict(signal=q["time"],side=q["side"],up=up,down=down,keep=q["side"]*(up-down)>0)


def replay(rows,exe):
    live,proof = {},{}
    for r in rows:
        k = r["event"]
        if r["kind"]==0:
            assert live.pop(k)["symbol"]==r["symbol"]
        elif r["kind"]==2:
            assert k not in live
            live[k] = r
        else:
            assert r["kind"]==1 and k not in proof
            proof[k] = vote(live,r)
    expected = [[v["up"],v["down"],int(v["keep"])] for v in proof.values()]
    assert json.loads(subprocess.check_output([exe],input=json.dumps(rows).encode()))==expected
    return proof


def evaluate(name,inputs,exe):
    book,ref,market,grid = inputs
    items = [t for t in book["tickets"] if not t["draw"]]
    events = messages(items,grid)
    proof = replay(events,exe)
    assert len(items)==len(proof)
    cut = grid[len(grid)//2]
    clipped = replay([r for r in events if r["time"]<=cut],exe)
    assert clipped=={k:v for k,v in proof.items() if v["signal"]<=cut}
    record = day.peer.audit(name,book,ref,market,grid,proof)
    day.stopped.classify(book,ref,record)
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    other = [alt.get(chain.cap.key(t),t) for t in book["tickets"]]
    stress = replay(messages([t for t in other if not t["draw"]],grid),exe)
    assert proof.keys()==stress.keys()
    changed = sorted(k for k in proof if proof[k]["keep"]!=stress[k]["keep"])
    if changed:
        cohort = [t for t in other if stress[t["event"]]["keep"]]
        record["alternate"] = {k:c.allocate(group,market,grid) for k,group in chain.cc.groups(cohort)}
    return dict(record,changed=changed,clipped=len(clipped),ties=sum(v["up"]==v["down"] for v in proof.values()))


def main(root):
    out = root/"okx26-mac-open-votes.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,_ = day.m.restore(day.pool.LEDGER)
    result.update(windows=chain.WINDOWS)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,RULE,prior.__file__,day.__file__,
        day.m.__file__,day.m.five.stats.__file__,day.peer.__file__,day.peer.q.__file__,day.stopped.__file__,
        day.stopped.blocks.__file__,chain.__file__,chain.cc.__file__,chain.fv.__file__,c.__file__])})
    with tempfile.TemporaryDirectory() as folder:
        exe = build(Path(folder))
        for name in chain.WINDOWS:
            result["periods"][name] = evaluate(name,start(name),exe)
    result["shared"] = day.peer.overlap(result["periods"])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
