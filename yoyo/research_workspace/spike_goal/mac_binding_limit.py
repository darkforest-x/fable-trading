"""Admit a native plan if projected notional fits the original cap.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_binding_limit <directory>
No allocation parameter is changed. A ticket can change category between
the signal close and the delayed quote; that fact is checked only afterwards.
"""
from collections import Counter
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_day_room as day
from . import mac_origin_pullback as prior
from . import observe as o

RULE = Path(__file__).with_name("radar")/"MacBindingLimit.swift"


def build(folder):
    bridge = folder/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let values = try JSONDecoder().decode([MacBindingLimit].self, from:data)
FileHandle.standardOutput.write(try JSONEncoder().encode(values.map { $0.eligible }))
""")
    exe = folder/"cap"
    subprocess.run(["swiftc","-O",str(RULE),str(bridge),"-o",str(exe)],check=True)
    return exe


def ask(row):
    """Use unrounded native stop at the decision close. Avoid any next-quote field."""
    return dict(close=row["close"],stop=row["stop"],side=row["side"],risk=c.RISK,cap=c.CAP)


def allowed(q):
    gap = q["side"]*(q["close"]-q["stop"])
    return (abs(q["side"])==1 and min(gap,q["stop"],q["close"],q["cap"],q["risk"])>0 and
            q["risk"]/gap<=q["cap"]/q["close"])


def attribution(items,a,proof):
    """Realized quote-side classifications of funded receipts, never used by admission."""
    funded = {v["event"]:v for v in a["accepted"]}
    cells = Counter()
    for t in items:
        k = t["event"]
        if k in funded:
            category = "free" if proof[k]["keep"] else "capped"
            paid = funded[k]
            cells[category+"_n"] += 1
            cells[category+"_net"] += paid["net"]
            cells[category+"_risk"] += paid["risk"]/paid["equity"]
            for key in ("gross","fees","friction","funding"):
                cells[category+"_"+key] += paid["risk"]*sum(v[key] for v in t["legs"])/2
    for key in ("gross","fees","friction","funding","net"):
        assert abs(sum(cells[tag+"_"+key] for tag in ("free","capped"))-a["components"][key])<1.e-6
    assert cells["free_n"]+cells["capped_n"]==a["trades"]
    return dict(cells)


def evaluate(name,inputs,sources,exe):
    book,ref,market,grid = inputs
    actual = {t["event"]:t for t in book["tickets"] if not t["draw"]}
    rows = day.pace.rows(name,sources,actual.keys())
    queries = {k:ask(r) for k,r in rows.items()}
    proof = {k:dict(side=r["side"],symbol=r["symbol"],model=r["model"],signal=r["t"],
                    close=r["close"],stop=r["stop"],mid=r["mid"],target=r["target"],origin=r["origin"],
                    keep=allowed(queries[k])) for k,r in rows.items()}
    assert day.pace.native.invoke(exe,list(queries.values()))==[r["keep"] for r in proof.values()]
    early = [k for k,v in proof.items() if v["signal"]<=grid[len(grid)//2]]
    assert day.pace.native.invoke(exe,[queries[k] for k in early])==[proof[k]["keep"] for k in early]
    day.pace.reconcile(name,actual,rows,grid,market)
    changes = Counter()
    for k,t in actual.items():
        at_quote = c.RISK/t["risk"]<=c.CAP/t["price"]
        if at_quote!=proof[k]["keep"]:
            changes["released" if at_quote else "newly_bound"] += 1
    data = day.peer.audit(name,book,ref,market,grid,proof)
    day.stopped.classify(book,ref,data)
    summary = {}
    for label,items in chain.cc.groups(book["tickets"]):
        summary[label] = {key:dict(attribution(items,account,proof),**prior.describe(items,account))
                          for key,account in (("original",ref[label]),("filtered",data["accounts"][label]))}
    return dict(data,clipped=len(early),quote_changes=dict(changes),summary=summary)


def main(root):
    out = root/"okx26-mac-binding-limit.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,sources = day.load()
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,RULE,prior.__file__,day.__file__])})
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
