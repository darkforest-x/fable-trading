"""Test absolute peer M3 majority on the complete Mac decision union.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_peer_majority <directory>
Assign the original close's vote to the corresponding paired control clocks.
The trigger symbol never contributes. Missing weeks before readiness abstain.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_cloud_change as old
from . import mac_day_room as day
from . import observe as o
from . import peers as p

RULE = Path(__file__).with_name("radar")/"MacPeerMajority.swift"
SIGNS = {"+":1,"-":-1,".":0}


def build(tmp):
    bridge = tmp/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let rows = try JSONDecoder().decode([MacPeerMajority].self,from:data)
FileHandle.standardOutput.write(try JSONEncoder().encode(rows.map { $0.eligible }))
""")
    exe = tmp/"peers"
    subprocess.run(["swiftc","-O",str(RULE),str(bridge),"-o",str(exe)],check=True)
    return exe


def query(symbol,side,signal,packets):
    """Use only the latest M15 after Monday availability, through the confirmed close."""
    week = old.week_window(signal)
    ready = week["end"]
    q = dict(symbol=symbol,signal=signal,ready=ready,direction=side,clock=None,votes={})
    evidence = dict(signal=signal,clock=None,up=0,down=0,peers=0,side=side,keep=False)
    if signal<ready+o.QUARTER:
        return q,evidence
    packet = packets[week["week"]]
    assert packet["start"]==week["start"]==ready-p.DAY and signal<packet["expires"]
    v = old.peer.decision(packet,symbol,signal)
    n = (signal-ready)//o.QUARTER
    at = ready+n*o.QUARTER
    assert at==v["clock"] and at<=signal<at+o.QUARTER
    states = {k:values[:n] for k,values in packet["states"].items()}
    assert v==old.peer.decision(dict(packet,states=states,cutoff=at),symbol,signal)
    votes = {k:SIGNS[values[-1]] for k,values in states.items()}
    sign = side*(v["up"]-v["down"])
    return dict(q,clock=at,votes=votes),dict(evidence,clock=at,up=v["up"],down=v["down"],peers=v["peers"],keep=sign>0)


def run(name,inputs,packets,prior,exe):
    book,ref,market,grid = inputs
    asks,proof = {},{}
    count = 0
    for t in book["tickets"]:
        if t["draw"]:
            continue
        k = t["event"]
        at = int(grid[t["i"]-1])
        assert at==t["time"]-o.FIVE and k not in asks
        asks[k],proof[k] = query(t["symbol"],t["side"],at,packets)
        if k.startswith(chain.PREFIX) and proof[k]["clock"] is not None:
            saved = prior[k[len(chain.PREFIX):]]
            assert all(proof[k][field]==saved[field] for field in ("clock","up","down","peers"))
            assert proof[k]["keep"]==saved["aligned"]
            count += 1
    assert old.invoke(exe,list(asks.values()))==[v["keep"] for v in proof.values()]
    data = day.peer.audit(name,book,ref,market,grid,proof)
    day.stopped.classify(book,ref,data)
    unavailable = sum(v["clock"] is None for v in proof.values())
    tied = sum(v["clock"] is not None and v["up"]==v["down"] for v in proof.values())
    return dict(data,checked=count,unavailable=unavailable,tied=tied)


def main(root):
    out = root/"okx26-mac-peer-majority.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,_ = day.m.restore(day.pool.LEDGER)
    feed = p.archive(old.old.BASE/"okx26-peer-cloud.json.gz",old.old.VOTES)
    earlier = p.archive(old.old.BASE/"okx26-peer-cloud-capital.json.gz",old.old.ACCOUNTS)
    assert all(result[k]==earlier[k] for k in ("versions","risk","costs"))
    assert feed["native"]["engines"]==day.radar.ENGINES
    assert feed["sources"][old.peer.BRIDGE.name]==o.sha(old.peer.BRIDGE)
    result.update(windows=chain.WINDOWS)
    result["inputs"].extend([old.old.VOTES,old.old.ACCOUNTS])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,RULE,old.__file__,old.peer.__file__,
             day.__file__,day.m.__file__,day.peer.__file__,day.peer.q.__file__,day.m.five.stats.__file__,
             day.stopped.__file__,day.stopped.blocks.__file__,chain.__file__,c.__file__])})
    with tempfile.TemporaryDirectory() as folder:
        exe = build(Path(folder))
        for name in chain.WINDOWS:
            packets = {k:feed["packets"][h] for k,h in feed["windows"][name].items()}
            result["periods"][name] = run(name,start(name),packets,earlier["periods"][name]["evidence"],exe)
    result["shared"] = day.peer.overlap(result["periods"])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
