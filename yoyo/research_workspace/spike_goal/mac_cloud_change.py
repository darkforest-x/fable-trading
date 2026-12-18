"""Require the latest change in peer M3 balance to support the signal.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_cloud_change <directory>
Only two completed native snapshots are passed to Swift. A direction from
the real order decides membership for all three original matching clocks.
"""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from yoyo.monitor.monday_fib import week_window
from . import after_m1 as chain
from . import capital as c
from . import cloud_m4 as old
from . import mac_quality as q
from . import observe as o
from . import peer_cloud as peer
from . import peer_cloud_capital as pc
from . import peers as p

RULE = Path(__file__).with_name("radar")/"MacCloudChange.swift"
BRIDGE = """
import Foundation
struct Ask: Decodable {
    let symbol: String
    let direction, signal, ready: Int
    let at: Int?
    let previous, current: [String:Int]?
    var result: Bool {
        MacCloudChange.admitted(symbol: symbol, direction: direction, signal: signal, ready: ready,
          previous: previous.map { .init(ready: ready, close: at! - MacCloudChange.quarter, votes: $0) },
          current: current.map { .init(ready: ready, close: at!, votes: $0) })
    }
}
let data = FileHandle.standardInput.readDataToEndOfFile()
let inputs = try JSONDecoder().decode([Ask].self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(inputs.map { $0.result }))
"""


def build(tmp):
    bridge = tmp/"main.swift"
    bridge.write_text(BRIDGE)
    exe = tmp/"observe"
    subprocess.run(["swiftc","-O",str(RULE),str(bridge),"-o",str(exe)],check=True)
    return exe


def invoke(exe,queries):
    payload = json.dumps(queries,allow_nan=False).encode()
    result = json.loads(subprocess.check_output([exe],input=payload))
    assert len(result)==len(queries) and all(type(v) is bool for v in result)
    return result


def query(t,feed,name):
    """Last two M15 snapshots strictly after the NY Monday completion and through the signal."""
    signal = t["time"]-o.FIVE
    window = week_window(signal)
    start,ready = window["start"],window["end"]
    answer = dict(symbol=t["symbol"],direction=t["side"],signal=signal,ready=ready)
    if signal<ready+2*o.QUARTER:
        return answer,dict(clock=None,before=None,after=None,keep=False)
    b = feed["packets"][feed["windows"][name][window["week"]]]
    assert start==b["start"] and ready==start+p.DAY and signal<b["expires"]
    a,z = (peer.decision(b,t["symbol"],at) for at in (signal-o.QUARTER,signal))
    assert z["clock"]-a["clock"]==o.QUARTER
    pos = (signal-ready)//o.QUARTER-1
    assert ready+(pos+1)*o.QUARTER==z["clock"]
    signs = {"-":-1,".":0,"+":1}
    def column(j):
        return {s:signs[v[j]] for s,v in b["states"].items()}
    before,after = a["up"]-a["down"],z["up"]-z["down"]
    keep = t["side"]*(after-before)>0
    return dict(answer,at=z["clock"],previous=column(pos-1),current=column(pos)),dict(
        before=before,after=after,keep=keep,clock=z["clock"])


def verify(book,feed,name,prior,exe):
    items = [t for t in book["tickets"] if not t["draw"]]
    requests,expected = zip(*(query(t,feed,name) for t in items))
    actual = invoke(exe,requests)
    assert all(x==y["keep"] for x,y in zip(actual,expected))
    # The independent archived tally concerns the last observation only, not its change.
    verified = 0
    for t,row in zip(items,expected):
        if t["event"].startswith(chain.PREFIX) and row["clock"] is not None:
            v = prior[t["event"][len(chain.PREFIX):]]
            assert v["clock"]==row["clock"] and v["up"]-v["down"]==row["after"]
            verified += 1
    evidence = {t["event"]:dict(v,signal=t["time"]-o.FIVE) for t,v in zip(items,expected)}
    assert len(evidence)==len(items)
    return evidence,verified


def main(root):
    out = root/"okx26-mac-cloud-change.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening = q.load()
    feed = p.archive(old.BASE/"okx26-peer-cloud.json.gz",old.VOTES)
    baseline = p.archive(old.BASE/"okx26-peer-cloud-capital.json.gz",old.ACCOUNTS)
    assert all(result[k]==baseline[k] for k in ("risk","costs","versions"))
    assert feed["native"]["engines"]==q.radar.ENGINES
    result["inputs"].extend([old.VOTES,old.ACCOUNTS])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,RULE,q.__file__,peer.__file__])})
    with tempfile.TemporaryDirectory() as tmp:
        exe = build(Path(tmp))
        result.update(swift=subprocess.check_output(["swiftc","--version"],text=True),
                      bridge=o.sha(Path(tmp)/"main.swift"))
        for name in chain.WINDOWS:
            book,prior,market,grid = opening(name)
            evidence,verified = verify(book,feed,name,baseline["periods"][name]["evidence"],exe)
            events = {k for k,v in evidence.items() if v["keep"]}
            record = q.audit(name,book,prior,market,grid,events)
            selected = pc.subset(book,events)
            counts = Counter(t["model"] for t in selected["tickets"] if not t["draw"])
            result["periods"][name] = dict(record,evidence=evidence,verified=verified,models=dict(counts),
                    unavailable=sum(v["clock"] is None for v in evidence.values()))
            print(name,verified,counts,flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
