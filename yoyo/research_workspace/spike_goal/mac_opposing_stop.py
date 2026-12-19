"""Test the latest other-side first-leg stop as prior evidence on the complete Mac book.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_opposing_stop <directory>
Observe independent plans, including unfunded ones. Pre-batch occupancy labels
are computed only after actual selection and allocation, never used in the vote.
"""
from collections import defaultdict
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_blocked_budget as blocks
from . import mac_peer_first_exit as peer
from . import mac_relative_day as pool
from . import mac_strong_m4 as m
from . import observe as o

RULE = Path(__file__).with_name("radar")/"MacOpposingStop.swift"


def build(folder):
    bridge = folder/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let input = try JSONDecoder().decode([MacOpposingStop.Input].self, from: data)
var listener = MacOpposingStop()
let flags = input.compactMap { listener.observe($0) }
FileHandle.standardOutput.write(try JSONEncoder().encode(flags))
""")
    exe = folder/"watch"
    subprocess.run(["swiftc","-O",str(RULE),str(bridge),"-o",str(exe)],check=True)
    return exe


def messages(tickets,grid):
    """Only signal identity and first-leg outcome at or before the completed signal bar."""
    events = []
    for t in tickets:
        if t["draw"]:
            continue
        signal = int(grid[t["i"]-1])
        assert signal+o.FIVE==t["time"] and t["side"] in (-1,1)
        week = m.pace.week_window(signal)
        body = dict(week=week["start"],event=t["event"],symbol=t["symbol"],side=t["side"])
        events.append(dict(body,time=signal))
        leg, = [v for v in t["legs"] if v["key"].endswith("/0")]
        close = int(grid[leg["j"]])
        assert t["time"]<close and t["time"]<=leg["exit_time"]<=close
        if close<week["expires"]:
            events.append(dict(body,time=close,stopped=leg["reason"]==1))
    return sorted(events,key=lambda x:(x["time"],"stopped" not in x,x["event"]))


def verify(rows,exe):
    """Compare the Swift state with a direct last-observation lookup, including ties."""
    receipts,proof = defaultdict(list),{}
    for v in rows:
        if "stopped" in v:
            receipts[v["symbol"],v["week"],v["side"]].append(v)
    for r in rows:
        if "stopped" in r:
            continue
        seq = receipts[r["symbol"],r["week"],-r["side"]]
        at = max((v["time"] for v in seq if v["time"]<=r["time"]),default=None)
        latest = {v["event"]:v["stopped"] for v in seq if v["time"]==at}
        assert r["event"] not in proof and r["event"] not in latest
        proof[r["event"]] = dict(signal=r["time"],batch=at,latest=latest,keep=bool(latest) and all(latest.values()))
    answers = json.loads(subprocess.check_output([exe],input=json.dumps(rows).encode()))
    assert answers==[v["keep"] for v in proof.values()]
    return proof


def classify(book,ref,record):
    """Join original missed-plan classifications only after all matched accounts settle."""
    for label,items in chain.cc.groups(book["tickets"]):
        tags = blocks.partition(items,ref[label])
        account = record["accounts"][label]
        groups = {}
        for k in blocks.CATEGORIES:
            rows = [v for v in account["accepted"] if tags[v["event"]]==k]
            groups[k] = dict(n=len(rows),win=sum(v["net"]>0 for v in rows),net=sum(v["net"] for v in rows))
        assert sum(v["n"] for v in groups.values())==account["trades"]
        assert abs(sum(v["net"] for v in groups.values())-account["components"]["net"])<1.e-6
        account["by_origin"] = groups


def evaluate(name,book,ref,market,grid,exe):
    rows = messages(book["tickets"],grid)
    proof = verify(rows,exe)
    prefix = verify([v for v in rows if v["time"]<=grid[len(grid)//2]],exe)
    assert prefix=={k:v for k,v in proof.items() if v["signal"]<=grid[len(grid)//2]}
    record = peer.audit(name,book,ref,market,grid,proof)
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    other = [alt.get(chain.cap.key(t),t) for t in book["tickets"]]
    check = verify(messages(other,grid),exe)
    assert check.keys()==proof.keys()
    changed = sorted(k for k,v in check.items() if proof[k]["keep"]!=v["keep"])
    if changed or alt:
        eligible = [t for t in other if check[t["event"]]["keep"]]
        record["alternate"] = {k:c.allocate(group,market,grid) for k,group in chain.cc.groups(eligible)}
    classify(book,ref,record)
    return dict(record,changed=changed,clipped=len(prefix))


def main(root):
    out = root/"okx26-mac-opposing-stop.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,_ = m.restore(pool.LEDGER)
    result.update(windows=chain.WINDOWS)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,RULE,blocks.__file__,peer.__file__,
        pool.__file__,m.__file__,m.five.stats.__file__,peer.q.__file__,chain.__file__,c.__file__])})
    with tempfile.TemporaryDirectory() as folder:
        exe = build(Path(folder))
        for name in chain.WINDOWS:
            result["periods"][name] = evaluate(name,*start(name),exe)
    result["shared"] = peer.overlap(result["periods"])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
