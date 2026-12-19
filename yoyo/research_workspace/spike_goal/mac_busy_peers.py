"""Check a counterfactual account for signals arriving while other coins occupy all slots.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_busy_peers <directory>
Use occupancy only at signal confirmation. Observed skip codes at the next
quote are diagnostic labels, never an input to the observer.
"""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_day_room as day
from . import mac_seat_at_close as shadow
from . import observe as o

RULE = Path(__file__).with_name("radar")/"MacBusyPeers.swift"


def build(folder):
    bridge = folder/"main.swift"
    bridge.write_text("""import Foundation
struct Request: Decodable { let slots: Int, events: [MacSeatAtClose] }
let data = FileHandle.standardInput.readDataToEndOfFile()
let input = try JSONDecoder().decode(Request.self,from:data)
let answers = MacSeatAtClose.otherCoinsFull(input.events,slots:input.slots)
FileHandle.standardOutput.write(try JSONEncoder().encode(answers))
""")
    exe = folder/"busy"
    subprocess.run(["swiftc","-O",str(shadow.RULE),str(RULE),str(bridge),"-o",str(exe)],check=True)
    return exe


def verify(rows,baseline,original,exe):
    """Only settled releases and earlier signals at their actual M5 quotes may occupy seats."""
    prior = shadow.check(rows,baseline,original)
    queries = [e for e in rows if e["kind"]==2]
    proof = {}
    for q in queries:
        k = q["event"]
        held = prior[k]["held"]
        assert q["time"]==prior[k]["signal"] and len(held)==len(set(held))<=c.SLOTS
        keep = len(held)==c.SLOTS and q["symbol"] not in held
        assert not (keep and prior[k]["keep"])
        proof[k] = dict(signal=q["time"],held=held,keep=keep)
    raw = json.dumps(dict(slots=c.SLOTS,events=rows)).encode()
    votes = json.loads(subprocess.check_output([exe],input=raw))
    assert votes==[v["keep"] for v in proof.values()]
    return proof


def evaluate(name,inputs,original,exe):
    book,ref,market,grid = inputs
    items = [t for t in book["tickets"] if not t["draw"]]
    ids = {t["event"] for t in items}
    events = shadow.messages(items,ids,grid)
    proof = verify(events,ref["all"],original,exe)
    assert ids==set(proof)
    cut = grid[len(grid)//2]
    early = verify([e for e in events if e["time"]<=cut],ref["all"],original,exe)
    assert early=={k:v for k,v in proof.items() if v["signal"]<=cut}
    rec = day.peer.audit(name,book,ref,market,grid,proof)
    day.stopped.classify(book,ref,rec)
    tags = day.stopped.blocks.partition(items,ref["all"])
    later = Counter(tags[k] for k,v in proof.items() if v["keep"])
    assert all(proof[k]["keep"] for k,v in tags.items() if v=="full")
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    other = [alt.get(chain.cap.key(t),t) for t in book["tickets"]]
    downside = c.allocate([t for t in other if not t["draw"]],market,grid)
    stress = verify(shadow.messages(other,ids,grid),downside,original,exe)
    changed = sorted(k for k in ids if proof[k]["keep"]!=stress[k]["keep"])
    if changed:
        chosen = [t for t in other if stress[t["event"]]["keep"]]
        rec["alternate"] = {k:c.allocate(group,market,grid) for k,group in chain.cc.groups(chosen)}
    return dict(rec,changed=changed,at_quote=dict(later),clipped=len(early))


def main(root):
    out = root/"okx26-mac-busy-peers.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,_ = day.m.restore(day.pool.LEDGER)
    result.update(windows=chain.WINDOWS)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,RULE,shadow.__file__,shadow.RULE,
        day.__file__,day.m.__file__,day.m.five.stats.__file__,day.peer.__file__,day.peer.q.__file__,
        day.stopped.__file__,day.stopped.blocks.__file__,chain.__file__,chain.cc.__file__,chain.fv.__file__,c.__file__])})
    with tempfile.TemporaryDirectory() as folder:
        original = shadow.build(Path(folder))
        exe = build(Path(folder))
        for name in chain.WINDOWS:
            result["periods"][name] = evaluate(name,start(name),original,exe)
    result["shared"] = day.peer.overlap(result["periods"])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
