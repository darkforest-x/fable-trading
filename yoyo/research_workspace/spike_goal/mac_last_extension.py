"""Use the last prior V4.2 H1 extension sweep to orient existing M1-M4 orders.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_last_extension <directory>
Only first M15 wicks per displayed box per side and NY week count, including
the last displayed box after escape. No orders are assigned to the wick itself.
"""
from collections import defaultdict
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_cross_active as active
from . import mac_peer_first_exit as peer
from . import mac_relative_day as pool
from . import mac_strong_m4 as m
from . import observe as o
from . import peers as p

RULE = Path(__file__).with_name("radar")/"MacLastExtension.swift"


def build(folder):
    bridge = folder/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let input = try JSONDecoder().decode([MacLastExtension.Update].self, from: data)
var state = MacLastExtension()
let answer = input.compactMap { state.observe($0) }
FileHandle.standardOutput.write(try JSONEncoder().encode(answer))
""")
    exe = folder/"side"
    subprocess.run(["swiftc","-O",str(RULE),str(bridge),"-o",str(exe)],check=True)
    return exe


def messages(items,grid,lo,hi):
    """Make the two observation clocks explicit, excluding exits, ranks and quotes."""
    rows = []
    for side,src,validate in [(1,lo,active.upper.signal.low.check),(-1,hi,active.upper.signal.check)]:
        for k,v in src.items():
            w = m.pace.week_window(v["t"]-o.FIVE)
            validate(v,w["start"],w["expires"])
            assert v["event"]==k and v["week"]==w["week"] and v["t"]==v["time"]
            rows.append(dict(week=v["week"],symbol=v["symbol"],side=side,event=k,time=v["t"],wick=True))
    for t in items:
        if not t["draw"]:
            signal = t["time"]-o.FIVE
            assert grid[t["i"]-1]==signal and t["side"] in (-1,1)
            week = m.pace.week_window(signal)["week"]
            rows.append(dict(week=week,symbol=t["symbol"],side=t["side"],event=t["event"],time=signal,wick=False))
    return sorted(rows,key=lambda v:(v["time"],v["wick"],v["event"]))


def verify(rows,exe):
    """Reconstruct each strict predecessor independently of the streaming Swift state."""
    by_coin = defaultdict(list)
    for r in rows:
        if r["wick"]:
            by_coin[r["week"],r["symbol"]].append(r)
    proof = {}
    for t in rows:
        if t["wick"]:
            continue
        before = [w for w in by_coin[t["week"],t["symbol"]] if w["time"]<t["time"]]
        at = max((w["time"] for w in before),default=None)
        latest = {w["event"]:w["side"] for w in before if w["time"]==at}
        assert t["event"] not in proof and len(latest)<=2
        proof[t["event"]] = dict(signal=t["time"],side=t["side"],at=at,latest=latest,
                                  keep=set(latest.values())=={t["side"]})
    payload = json.dumps([{k:v for k,v in r.items() if k!="event"} for r in rows]).encode()
    votes = json.loads(subprocess.check_output([exe],input=payload))
    assert votes==[v["keep"] for v in proof.values()]
    return proof


def load():
    result,start,_ = m.restore(pool.LEDGER)
    lower = active.upper.signal.lower
    lo = p.archive(lower.ROOT/"okx26-mac-first-cross-capital.json.gz",lower.LEDGER)
    hi = p.archive(active.SOURCE,active.SHA)
    assert lower.FEED in lo["inputs"] and lower.FEED in hi["inputs"]
    assert {k:tuple(v) for k,v in lo["windows"].items()}==chain.WINDOWS and hi["windows"]==lo["windows"]
    assert all(lo[k]==hi[k]==result[k] for k in ("versions","risk","costs"))
    result["inputs"].extend([lower.LEDGER,active.SHA])
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,RULE,active.__file__,peer.__file__,
              active.upper.signal.low.__file__,active.upper.signal.__file__,m.pace.__file__,m.__file__,
              pool.__file__,m.five.stats.__file__,peer.q.__file__,chain.__file__,c.__file__])})
    return result,start,lo["periods"],hi["periods"]


def main(root):
    out = root/"okx26-mac-last-extension.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,lo,hi = load()
    with tempfile.TemporaryDirectory() as tmp:
        exe = build(Path(tmp))
        for name in chain.WINDOWS:
            book,ref,market,grid = start(name)
            rows = messages(book["tickets"],grid,lo[name]["observed"],hi[name]["observed"])
            proof = verify(rows,exe)
            cut = int(grid[len(grid)//2])
            part = verify([r for r in rows if r["time"]<=cut],exe)
            assert part=={k:v for k,v in proof.items() if v["signal"]<=cut}
            record = peer.audit(name,book,ref,market,grid,proof)
            result["periods"][name] = dict(record,clipped=len(part),observations=len(rows)-len(proof))
    result["shared"] = peer.overlap(result["periods"])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
