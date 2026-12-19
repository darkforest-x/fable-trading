"""Compare the native potential payout against earlier peer plans in both slots.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_room_votes <directory>
Compare the same pre-quote, both-target hypothetical return as MacDayRoom.
No exit, actual quote, fill, funding tick or later return goes to the observer.
"""
from bisect import bisect_left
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
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-day-room-okx26-20261219-v1"/"okx26-mac-day-room.json.gz"
SHA = "fa5f2400a9fce5adb2ad4c0b673d537f570d01a4ed9707d284b7d14b5ea009b5"
RULE = Path(__file__).with_name("radar")/"MacRoomVotes.swift"


def build(folder):
    main = folder/"main.swift"
    main.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let rows = try JSONDecoder().decode([MacRoomVotes.Signal].self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(MacRoomVotes.check(rows)))
""")
    exe = folder/"relative-room"
    subprocess.run(["swiftc","-O",str(RULE),str(main),"-o",str(exe)],check=True)
    return exe


def verify(rows,exe):
    """Latest prior close per other coin since NY Monday. Observations need not be funded."""
    first = defaultdict(lambda:defaultdict(dict))
    ordered = sorted(rows,key=lambda v:(v["time"],-v["score"],v["event"]))
    for v in ordered:
        first[v["week"]][v["symbol"]].setdefault(v["time"],v["gain"])
    series = {week:{s:(sorted(history),history) for s,history in coins.items()}
              for week,coins in first.items()}
    proof = {}
    for v in ordered:
        at,s = v["time"],v["symbol"]
        peers = []
        for coin,(times,gains) in series[v["week"]].items():
            index = bisect_left(times,at)
            if coin!=s and index:
                peers.append(gains[times[index-1]])
        lower = sum(g<v["gain"] for g in peers)
        proof[v["event"]] = dict(signal=at,lower=lower,n=len(peers),keep=2*lower>len(peers))
    assert len(ordered)==len(proof)
    payload = [{k:r[k] for k in ("week","time","symbol","gain")} for r in ordered]
    def run(data):
        return json.loads(subprocess.check_output([exe],input=json.dumps(data,allow_nan=False).encode()))
    votes = run(payload)
    assert votes==[[v["lower"],v["n"],int(v["keep"])] for v in proof.values()]
    cut = len(payload)//2
    assert run(payload[:cut])==votes[:cut]
    return proof


def seats(items,account):
    """Attribute concurrent entries after allocation, releasing same-clock exits first."""
    lookup = {t["event"]:t for t in items}
    legs = {"first":[],"second":[]}
    active = {}
    for paid in account["accepted"]:
        t = lookup[paid["event"]]
        active = {s:z for s,z in active.items() if z>t["i"]}
        assert t["symbol"] not in active and len(active)<c.SLOTS==2
        legs["second" if active else "first"].append(paid["net"])
        active[t["symbol"]] = t["last"]
    assert abs(sum(sum(v) for v in legs.values())-account["components"]["net"])<1.e-6
    return {k:dict(trades=len(v),wins=sum(x>0 for x in v),net=sum(v)) for k,v in legs.items()}


def evaluate(name,inputs,old,exe):
    book,ref,market,grid = inputs
    actual = [t for t in book["tickets"] if not t["draw"]]
    previous = old["proof"]
    assert previous.keys()=={t["event"] for t in actual}
    baseline = day.peer.q.pc.subset(book,{k for k,v in previous.items() if v["keep"]})
    chain.check_book(baseline,old["accounts"],market,grid)
    rows = []
    for t in actual:
        k = t["event"]
        at = previous[k]["signal"]
        assert at==t["time"]-o.FIVE==grid[t["i"]-1]
        rows.append(dict(event=k,time=at,week=day.pace.week_window(at)["start"],symbol=t["symbol"],
                         score=t["score"],gain=previous[k]["gain"]))
    proof = verify(rows,exe)
    result = day.peer.audit(name,book,ref,market,grid,proof)
    for k,items in chain.cc.groups(book["tickets"]):
        after,before = result["accounts"][k],old["accounts"][k]
        after.update(seats=seats(items,after),prior_seats=seats(items,before),
                     prior_room=before["end"],prior_room_dd=before["max_dd"],
                     vs_absolute=chain.effect(before,after,set()))
    if name=="recent":
        account = result["accounts"]["all"]
        net = {v["event"]:v["net"] for v in account["accepted"]}
        refused = dict(account["skips"])
        result["eth"] = {k:dict(v,gain=previous[k]["gain"],net=net.get(k),
                              status=refused.get(k,"paid" if v["keep"] else "filtered"))
                         for k,v in proof.items() if "/ETH-USDT-SWAP/2026-12-14/M2-A/" in k
                         and 1797436800000<=v["signal"]<1797523200000}
    return dict(result,missing=sum(not v["n"] for v in proof.values()))


def main(root):
    out = root/"okx26-mac-room-votes.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(SOURCE,SHA)
    result,start,_ = day.m.restore(day.pool.LEDGER)
    assert all(old[k]==result[k] for k in ("risk","costs","versions"))
    assert {k:tuple(v) for k,v in old["windows"].items()}==chain.WINDOWS
    for f in map(Path,[day.__file__,day.RULE,day.radar.__file__,day.pace.__file__,c.__file__]):
        assert old["sources"][f.name]==o.sha(f)
    result.update(windows=chain.WINDOWS,swift=subprocess.check_output(["swiftc","--version"],text=True))
    result["inputs"].append(SHA)
    files = [__file__,RULE,day.__file__,day.RULE,day.peer.__file__,day.pace.__file__,day.peer.q.__file__,
             day.m.five.stats.__file__,day.peer.q.pc.__file__,sys.modules[day.pace.week_window.__module__].__file__,
             chain.__file__,chain.cc.__file__,chain.fv.__file__,chain.mk.__file__,chain.rc.__file__,c.__file__]
    result["sources"].update({f.name:o.sha(f) for f in map(Path,files)})
    with tempfile.TemporaryDirectory() as tmp:
        exe = build(Path(tmp))
        for name in chain.WINDOWS:
            result["periods"][name] = evaluate(name,start(name),old["periods"][name],exe)
    result["shared"] = day.peer.overlap(result["periods"])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
