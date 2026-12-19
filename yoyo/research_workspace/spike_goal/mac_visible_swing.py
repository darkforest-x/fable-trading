"""Check whether yesterday's ordered price moves cover today's outstanding target.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_visible_swing <directory>
Start with the registered day-room plans. Last 288 five-minute returns only.
There is no use of actual trade duration, other coins or later realized moves.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import after_m1 as chain
from . import capital as c
from . import mac_day_room as day
from . import observe as o
from . import peers as p

INPUT = p.ROOT/"exp-spike-mac-day-room-okx26-20261219-v1"/"okx26-mac-day-room.json.gz"
DIGEST = "fa5f2400a9fce5adb2ad4c0b673d537f570d01a4ed9707d284b7d14b5ea009b5"
RULE = Path(__file__).with_name("radar")/"MacVisibleSwing.swift"


def build(folder):
    bridge = folder/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let inputs = try JSONDecoder().decode([MacVisibleSwing].self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(inputs.map { $0.eligible }))
""")
    exe = folder/"swing"
    subprocess.run(["swiftc","-O",str(RULE),str(bridge),"-o",str(exe)],check=True)
    return exe


def probe(row,t,market,grid):
    """Only M5 closes at decision minus 24h through decision inclusive, and native final target."""
    end = t["i"]-1
    assert end>=288 and row["t"]==grid[end]==t["time"]-o.FIVE and grid[end]-grid[end-288]==p.DAY
    prices = market[row["symbol"]][0][end-288:end+1]
    assert len(prices)==289 and np.isfinite(prices).all() and (prices>0).all() and prices[-1]==row["close"]
    assert row["side"]==t["side"] and row["symbol"]==t["symbol"]
    return dict(side=row["side"],target=row["target"],closes=prices.tolist())


def witness(q):
    """Find a best ordered pair via reverse suffix targets, independently of Swift."""
    arr = np.asarray(q["closes"])
    side = q["side"]
    assert len(arr)==289 and side in (-1,1)
    best = np.maximum.accumulate(side*arr[:0:-1])[::-1]
    i = int(np.argmax(best/arr[:-1]))
    j = i+1+int(np.argmax(side*arr[i+1:]))
    assert 0<=i<j<=288 and side*arr[j]==best[i]
    keep = side*arr[j]*arr[-1]>=side*arr[i]*q["target"]
    return dict(keep=bool(keep),side=side,i=i,j=j,start=arr[i],finish=arr[j],close=arr[-1],target=q["target"])


def evaluate(name,inputs,sources,before,exe):
    full,ref,market,grid = inputs
    ids = {k for k,v in before["proof"].items() if v["keep"]}
    subset = day.peer.q.pc.subset(full,ids)
    chain.check_book(subset,before["accounts"],market,grid)
    actual = {v["event"]:v for v in subset["tickets"] if not v["draw"]}
    rows = day.pace.rows(name,sources,ids)
    asks,proof = {},{}
    for k,r in rows.items():
        prev = before["proof"][k]
        assert prev==dict(day.project(day.query(r)),signal=r["t"])
        asks[k] = probe(r,actual[k],market,grid)
        proof[k] = dict(witness(asks[k]),signal=r["t"])
    invoke = day.pace.native.invoke
    assert invoke(exe,list(asks.values()))==[v["keep"] for v in proof.values()]
    prefix = {k:v for k,v in asks.items() if proof[k]["signal"]<=grid[len(grid)//2]}
    assert invoke(exe,list(prefix.values()))==[proof[k]["keep"] for k in prefix]
    day.pace.reconcile(name,actual,rows,grid,market)
    rec = day.peer.audit(name,subset,before["accounts"],market,grid,proof)
    day.stopped.classify(full,ref,rec)
    return dict(rec,clipped=len(prefix))


def main(root):
    out = root/"okx26-mac-visible-swing.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,sources = day.load()
    baseline = p.archive(INPUT,DIGEST)
    assert all(baseline[k]==result[k] for k in ("inputs","versions","costs","risk"))
    assert baseline["sources"]["mac_day_room.py"]==o.sha(Path(day.__file__))
    result["inputs"].append(DIGEST)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,RULE,day.__file__,
                    day.peer.q.pc.__file__,chain.fv.__file__,chain.__file__,c.__file__])})
    with tempfile.TemporaryDirectory() as folder:
        exe = build(Path(folder))
        for name in chain.WINDOWS:
            result["periods"][name] = evaluate(name,start(name),sources,baseline["periods"][name],exe)
    result["shared"] = day.peer.overlap(result["periods"])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
