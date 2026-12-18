"""Condition the M15 M2-A on reclaim of the original single H1 box low.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_cross_reclaim <directory>
Only source closes and the frozen pre-cross range enter Swift. This is a
retrospective test motivated by the reviewed ETH observations.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import early_mac_capital as mac
from . import mac_cloud_change as native
from . import mac_first_cross_capital as cross
from . import mac_union as union
from . import observe as o
from . import peers as p

ROOT = p.ROOT/"exp-spike-mac-first-cross-okx26-20261219-v1"
FEED = "4c248e033cf7ac4e6541d1c21e58e9d04abaa47750dc149fb016febcdfc14c20"
LEDGER = "23ab53156b340ed0fd3c07d790c6b9921cf3bf74968aaeff31f886cebcc88a2a"
RULE = Path(__file__).with_name("radar")/"MacCrossReclaim.swift"


def build(folder):
    main = folder/"main.swift"
    main.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let values = try JSONDecoder().decode([MacCrossReclaim].self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(values.map { $0.eligible }))
""")
    exe = folder/"reclaim"
    subprocess.run(["swiftc","-O",str(RULE),str(main),"-o",str(exe)],check=True)
    return exe


def query(row,w):
    """Only the M15 decision close and known H1 lower edge of the strictly earlier sweep."""
    assert row["model"]=="M2-A" and row["arm"]=="V3" and row["side"]==1
    assert row["symbol"]==w["symbol"] and row["week"]==w["week"]
    assert w["ready"]<=w["t"]-o.QUARTER and w["t"]<row["t"]
    assert row["t"]%o.QUARTER==w["t"]%o.QUARTER==0
    return dict(ready=w["ready"],crossing=w["t"],decision=row["t"],bottom=w["bottom"],close=row["close"])


def evaluate(name,inputs,batches,index,prior,exe):
    raw,_,left,_,market,grid,weekly = inputs[:7]
    watches = cross.watches(name,batches,index,grid)
    previous,aliases = cross.earlier.links(watches,weekly)
    assert watches==prior["observed"] and previous==prior["parents"] and aliases==prior["aliases"]
    book,copies = chain.extend(raw,weekly,previous)
    assert copies==prior["copies"]
    chain.check_book(book,prior["accounts"],market,grid)
    rows = [r for b in batches if b["period"]==name for r in b["rows"] if r["event"] in previous and "levels" in r]
    probes = {r["event"]:query(r,watches[previous[r["event"]]]) for r in rows}
    assert len(rows)==len(probes) and probes.keys()==previous.keys()
    flags = native.invoke(exe,list(probes.values()))
    actual = {t["event"]:t for t in weekly["tickets"] if not t["draw"]}
    parents = {}
    for k,keep in zip(probes,flags):
        candidate = actual[k]
        i = candidate["i"]-1
        close = float(market[candidate["symbol"]][0][i])
        w = watches[previous[k]]
        assert int(grid[i])==probes[k]["decision"] and close==probes[k]["close"]
        assert keep==(close>=w["bottom"])
        if keep:
            parents[k] = previous[k]
    info = mac.fast.references(name,[batches],dict.fromkeys(parents,0),
                dict(tickets=list(watches.values())),weekly,parents,clocks=("15m",))
    assert all(prior["reference"][k]==r for k,r in info.items())
    record = chain.evaluate(name,raw,weekly,left,market,grid,parents)
    stats = mac.fast.details(record,mac.pc.subset(weekly,set(parents)),info,market,grid)
    record.update(reference=info,probes=probes,aliases=aliases,details=stats)
    for label,v in record["accounts"].items():
        prev = prior["accounts"][label]
        v.update(cross_end=prev["end"],cross_delta=v["end"]-prev["end"],m1_end=prev["m1_end"])
    print(name,len(previous),len(parents),stats["all"]["funded"]["n"],
          stats["all"]["signals"]["paid_final"],flush=True)
    return record


def main(root):
    out = root/"okx26-mac-cross-reclaim.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,_ = mac.load(union.ROOT,union.SHA)
    data = p.archive(ROOT/"okx26-mac-first-cross.json.gz",FEED)
    prior = p.archive(ROOT/"okx26-mac-first-cross-capital.json.gz",LEDGER)
    assert all(prior[k]==result[k] for k in ("versions","risk","costs"))
    assert {k:tuple(v) for k,v in prior["windows"].items()}==chain.WINDOWS
    assert prior["inputs"]==result["inputs"]+[FEED,union.LEDGER]+data["inputs"]
    index = {b["feed_sha"]:b for b in data["batches"]}
    batches = [b for doc,_ in cross.probe.inputs() for b in doc["batches"]]
    assert index.keys()=={b["feed_sha"] for b in batches}
    result.update(windows=chain.WINDOWS,inputs=prior["inputs"]+[LEDGER])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,RULE,mac.__file__,chain.__file__,
                          cross.__file__,cross.earlier.__file__,cross.probe.__file__,native.__file__])})
    with tempfile.TemporaryDirectory() as tmp:
        exe = build(Path(tmp))
        for name in chain.WINDOWS:
            result["periods"][name] = evaluate(name,start(name),batches,index,prior["periods"][name],exe)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
