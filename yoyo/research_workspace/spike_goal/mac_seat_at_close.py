"""Filter peer-supported M4-A at signal time with prior shadow occupancy.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_seat_at_close <directory>
Only receive earlier orders at their delayed quote and release notices at their
closed final leg. New signals never compete until the next quoted M5 close.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_peer_four as prior
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-peer-four-okx26-20261219-v1"/"okx26-mac-peer-four.json.gz"
DIGEST = "b7942e929d062e3cdb3dd23b4dc0c61b65548e2c6b563dff9a8ce1e8f9e51719"
RULE = Path(__file__).with_name("radar")/"MacSeatAtClose.swift"


def build(folder):
    bridge = folder/"main.swift"
    bridge.write_text("""import Foundation
struct Input: Decodable {
    let slots: Int
    let events: [MacSeatAtClose]
}
let data = FileHandle.standardInput.readDataToEndOfFile()
let p = try JSONDecoder().decode(Input.self,from:data)
FileHandle.standardOutput.write(try JSONEncoder().encode(MacSeatAtClose.replay(p.events,slots:p.slots)))
""")
    exe = folder/"seat"
    subprocess.run(["swiftc","-O",str(RULE),str(bridge),"-o",str(exe)],check=True)
    return exe


def messages(items,ids,grid):
    """At the same close apply releases, then quotes in fixed priority, then queries."""
    events = []
    for t in items:
        if t["draw"]:
            continue
        k = t["event"]
        at = t["time"]
        assert grid[t["i"]]==at and t["i"]<t["last"]==max(r["j"] for r in t["legs"])
        base = dict(event=k,symbol=t["symbol"])
        events.append(dict(base,time=at,kind=1,score=t["score"]))
        events.append(dict(base,time=int(grid[t["last"]]),kind=0))
        if k in ids:
            events.append(dict(base,time=at-o.FIVE,kind=2))
    return sorted(events,key=lambda e:(e["time"],e["kind"],-e.get("score",0),e["event"]))


def check(events,account,exe):
    """Swift sees no funding labels. Verify prior observed fills against the frozen account."""
    admitted = {v["event"] for v in account["accepted"]}
    active,answers,proof = {},[],{}
    for r in events:
        k = r["event"]
        if r["kind"]==0:
            active.pop(k,None)
        elif r["kind"]==1:
            funded = k in admitted
            if funded:
                active[k] = r["symbol"]
            answers.append(funded)
        else:
            held = sorted(active.values())
            can = len(held)<c.SLOTS and r["symbol"] not in held
            proof[k] = dict(signal=r["time"],held=held,keep=can)
            answers.append(can)
    import json
    payload = json.dumps(dict(slots=c.SLOTS,events=events)).encode()
    result = json.loads(subprocess.check_output([exe],input=payload))
    assert result==answers
    return proof


def evaluate(name,inputs,majority,before,exe):
    book,_,market,grid = inputs
    aligned,ids = prior.select(book,majority["proof"])
    assert ids==set(before["chosen"])
    pc = prior.prior.pc
    pool = pc.subset(book,aligned)
    focused = pc.subset(pool,ids)
    chain.check_book(pool,majority["accounts"],market,grid)
    chain.check_book(focused,before["accounts"],market,grid)
    events = messages(pool["tickets"],ids,grid)
    shadow = majority["accounts"]["all"]
    proof = check(events,shadow,exe)
    assert proof.keys()==ids
    cut = int(grid[len(grid)//2])
    clipped = check([r for r in events if r["time"]<=cut],shadow,exe)
    assert clipped=={k:v for k,v in proof.items() if v["signal"]<=cut}
    keep = {k for k,v in proof.items() if v["keep"]}
    data = prior.prior.pc.contrast(name,focused,before["accounts"],market,grid,keep)
    for label,account in data["accounts"].items():
        account["migration"] = prior.prior.changed(majority["accounts"][label],account)
    sub = pc.subset(focused,keep)
    weeks = prior.cal.blocks(sub["tickets"])
    influence = {w:prior.cal.settle(sub,omit,market,grid) for w,omit in sorted(weeks.items())}
    profit = {label:prior.cal.describe({w:v[label]["end"]-c.CAPITAL for w,v in influence.items()})
              for label in data["accounts"]}
    return dict(data,proof=proof,clipped=len(clipped),weeks=influence,profit=profit,
                independent=prior.old.day.m.five.stats.cell(book["tickets"],keep))


def main(root):
    out = root/"okx26-mac-seat-at-close.json.gz"
    if out.exists():
        raise FileExistsError(out)
    day = prior.old.day
    result,start,_ = day.m.restore(day.pool.LEDGER)
    majority = p.archive(prior.SOURCE,prior.DIGEST)
    before = p.archive(SOURCE,DIGEST)
    assert all(result[k]==majority[k]==before[k] for k in ("versions","costs","risk"))
    assert prior.DIGEST in before["inputs"] and before["sources"]["mac_peer_four.py"]==o.sha(Path(prior.__file__))
    assert {k:tuple(v) for k,v in before["windows"].items()}==chain.WINDOWS
    result.update(windows=chain.WINDOWS)
    result["inputs"].extend([prior.DIGEST,DIGEST])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,RULE,prior.__file__,prior.old.__file__,
        prior.prior.__file__,prior.prior.pc.__file__,prior.cal.__file__,day.m.__file__,day.m.five.stats.__file__,
        day.peer.__file__,chain.__file__,chain.cc.__file__,chain.fv.__file__,chain.cap.__file__,c.__file__])})
    with tempfile.TemporaryDirectory() as folder:
        exe = build(Path(folder))
        for name in chain.WINDOWS:
            result["periods"][name] = evaluate(name,start(name),majority["periods"][name],before["periods"][name],exe)
    result["shared"] = day.peer.overlap(result["periods"])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
