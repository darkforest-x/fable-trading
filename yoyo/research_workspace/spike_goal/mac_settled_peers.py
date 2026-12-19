"""Use only other symbols' previous, fully settled native proposals.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_settled_peers <directory>
An independent Python as-of join checks a streaming Swift observer. Returns
are visible only on final M5 settlement, never at candidate creation.
"""
from bisect import bisect_right
from collections import defaultdict
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_day_room as day
from . import observe as o

RULE = Path(__file__).with_name("radar")/"MacSettledPeers.swift"


def build(folder):
    bridge = folder/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let events = try JSONDecoder().decode([MacSettledPeers.Message].self, from: data)
var watcher = MacSettledPeers()
let choices = events.compactMap { watcher.observe($0) }
FileHandle.standardOutput.write(try JSONEncoder().encode(choices))
""")
    exe = folder/"settled"
    subprocess.run(["swiftc","-O",str(RULE),str(bridge),"-o",str(exe)],check=True)
    return exe


def messages(items,grid):
    """Use quotes only to date queries. Publish the net sign when both legs have exited."""
    out = []
    for t in items:
        if t["draw"]:
            continue
        at = t["time"]-o.FIVE
        assert at==grid[t["i"]-1] and t["i"]<t["last"]==max(leg["j"] for leg in t["legs"])
        assert all(t["time"]<=v["exit_time"]<=grid[v["j"]] for v in t["legs"])
        data = dict(event=t["event"],symbol=t["symbol"],channel=t["model"]+"/"+str(t["side"]))
        out.append(dict(data,time=at,kind=1,start=day.pace.week_window(at)["start"]))
        out.append(dict(data,time=int(grid[t["last"]]),kind=0,profitable=bool(t["net_r"]>0),score=t["score"]))
    return sorted(out,key=lambda r:(r["time"],r["kind"],r["event"]))


def join(rows):
    """Latest completed peer per subtype and direction after NY Monday 00:00, through signal."""
    by_coin = defaultdict(lambda:defaultdict(dict))
    for r in rows:
        if r["kind"]==0:
            history = by_coin[r["channel"]][r["symbol"]]
            key = (-r["score"],r["event"],r["profitable"])
            history[r["time"]] = min(history.get(r["time"],key),key)
    histories = {k:{s:(sorted(h),h) for s,h in coins.items()} for k,coins in by_coin.items()}
    proof = {}
    for q in rows:
        if q["kind"]!=1:
            continue
        assert q["event"] not in proof and "profitable" not in q
        votes = []
        for s,(clocks,h) in histories.get(q["channel"],{}).items():
            if s==q["symbol"]:
                continue
            j = bisect_right(clocks,q["time"])-1
            if j>=0 and q["start"]<clocks[j]:
                assert clocks[j]<=q["time"] and h[clocks[j]][1]!=q["event"]
                votes.append(h[clocks[j]][2])
        wins = sum(votes)
        losses = len(votes)-wins
        proof[q["event"]] = dict(signal=q["time"],wins=wins,losses=losses,keep=wins>losses)
    return proof


def replay(rows,exe):
    proof = join(rows)
    expected = [[v["wins"],v["losses"],int(v["keep"])] for v in proof.values()]
    assert json.loads(subprocess.check_output([exe],input=json.dumps(rows).encode()))==expected
    return proof


def evaluate(name,inputs,exe):
    book,ref,market,grid = inputs
    events = messages(book["tickets"],grid)
    proof = replay(events,exe)
    cut = grid[len(grid)//2]
    clipped = replay([r for r in events if r["time"]<=cut],exe)
    assert clipped=={k:v for k,v in proof.items() if v["signal"]<=cut}
    assert len(events)==len(proof)*2
    record = day.peer.audit(name,book,ref,market,grid,proof)
    day.stopped.classify(book,ref,record)
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    other = [alt.get(chain.cap.key(t),t) for t in book["tickets"]]
    stress = replay(messages(other,grid),exe)
    assert proof.keys()==stress.keys()
    changed = sorted(k for k in proof if proof[k]["keep"]!=stress[k]["keep"])
    if changed:
        cohort = [t for t in other if stress[t["event"]]["keep"]]
        record["alternate"] = {k:c.allocate(group,market,grid) for k,group in chain.cc.groups(cohort)}
    empty = sum(not (v["wins"] or v["losses"]) for v in proof.values())
    tied = sum(v["wins"]==v["losses"]>0 for v in proof.values())
    return dict(record,changed=changed,clipped=len(clipped),empty=empty,tied=tied)


def main(root):
    out = root/"okx26-mac-settled-peers.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,_ = day.m.restore(day.pool.LEDGER)
    result.update(windows=chain.WINDOWS)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,RULE,day.__file__,day.pace.__file__,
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
