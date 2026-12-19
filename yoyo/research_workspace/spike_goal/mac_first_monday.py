"""Test one observable first-target condition across the six Mac signal clocks.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_first_monday <directory>
The matching Monday must have completed. Only the decision close can price the
indicative M2-A first target. Preserve the later native fill and all leg costs.
"""
from collections import Counter
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_day_room as day
from . import mac_runner_cost as runner
from . import observe as o
from . import radar
from . import week_inside as week

RULE = Path(__file__).with_name("radar")/"MacFirstMonday.swift"


def build(folder):
    main = folder/"main.swift"
    main.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let signals = try JSONDecoder().decode([MacFirstMonday].self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(signals.map { $0.eligible }))
""")
    exe = folder/"first"
    subprocess.run(["swiftc","-O",str(RULE),str(main),"-o",str(exe)],check=True)
    return exe


def query(row,read=week.levels):
    """Expose only the active week's completed Monday and the native confirmed plan."""
    signal = row["t"]
    clock = day.pace.week_window(signal)
    q = {k:row[k] for k in ("model","close","mid","target","stop")}
    q.update(signal=signal,ready=clock["end"],low=None,high=None)
    levels = radar.levels(row,q["close"],0.)
    assert levels
    digest,keep = None,False
    if clock["end"]<=signal:
        box = read(row["symbol"],clock["start"])
        assert box["start"]==clock["start"] and box["ready"]==clock["end"]
        q.update(high=box["high"],low=box["low"])
        digest = box["digest"]
        keep = q["low"]<=levels[1]<=q["high"]
    return q,dict(q,first=levels[1],digest=digest,keep=keep)


def count(items,account):
    """Attribute the funded native halves; a positive expiry is not a first target."""
    stats = runner.audit(items,account)
    groups = stats["groups"]
    missed = [groups[k] for k in ("equal_miss","first_miss")]
    paid = stats["partial"]["n"]+groups["equal_target"]["n"]
    assert paid+sum(v["n"] for v in missed)==account["trades"]
    return dict(first=paid,partial=stats["partial"]["n"],second=groups["target"]["n"],
                missed_net=sum(v["net"] for v in missed),trades=account["trades"],
                independent=sum(any(l["key"].endswith("/0") and l["reason"]==4
                                    for l in t["legs"]) for t in items))


def evaluate(name,inputs,sources,exe):
    book,ref,market,grid = inputs
    actual = {t["event"]:t for t in book["tickets"] if not t["draw"]}
    rows = day.pace.rows(name,sources,actual.keys())
    asks,proof = {},{}
    for k,r in rows.items():
        asks[k],proof[k] = query(r)
    cut = grid[len(grid)//2]
    early = [k for k,v in proof.items() if v["signal"]<=cut]
    for keys in (list(asks),early):
        assert day.pace.native.invoke(exe,[asks[k] for k in keys])==[proof[k]["keep"] for k in keys]
    day.pace.reconcile(name,actual,rows,grid,market)
    rec = day.peer.audit(name,book,ref,market,grid,proof)
    day.stopped.classify(book,ref,rec)
    cuts = Counter("waiting" if q["low"] is None else "inside" if q["keep"] else "outside"
                   for q in proof.values())
    for label,items in chain.cc.groups(book["tickets"]):
        acc = rec["accounts"][label]
        selected = [t for t in items if proof[t["event"]]["keep"]]
        acc["first_before"] = count(items,ref[label])
        acc["first_after"] = count(selected,acc)
    return dict(rec,clipped=len(early),cuts=dict(cuts))


def main(root):
    out = root/"okx26-mac-first-monday.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,sources = day.load()
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,RULE,week.__file__,
        runner.__file__,day.__file__,day.pace.week_window.__code__.co_filename])})
    result["swift_version"] = subprocess.check_output(["swiftc","--version"],text=True)
    with tempfile.TemporaryDirectory() as tmp:
        exe = build(Path(tmp))
        for name in chain.WINDOWS:
            result["periods"][name] = evaluate(name,start(name),sources,exe)
    result["shared"] = day.peer.overlap(result["periods"])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
