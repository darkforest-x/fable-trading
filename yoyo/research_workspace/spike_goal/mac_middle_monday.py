"""Keep only original midpoint reclaims with a Monday-high V3 plan.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_middle_monday <directory>
No chart outcome or subsequent quote is used to choose the native target.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_reclaim_calendar as cal
from . import observe as o
from . import peers as p

mid = cal.mid
RULE = Path(__file__).with_name("radar")/"MacMiddleMonday.swift"


def build(tmp):
    bridge = tmp/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let probes = try JSONDecoder().decode([MacMiddleMonday].self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(probes.map { $0.eligible }))
""")
    exe = tmp/"monday"
    subprocess.run(["swiftc","-O",str(RULE),str(bridge),"-o",str(exe)],check=True)
    return exe


def query(r,box,proof):
    """The NY Monday high from 288 M5 bars and unmodified M15 target at confirmation."""
    assert r["arm"]=="V3" and r["model"]=="M2-A" and r["side"]==1
    assert proof["keep"] and proof["ready"]<proof["crossing"]<proof["decision"]==r["t"]
    assert proof["close"]==r["close"] and r["close"]>=proof["mid"]
    assert box["ready"]<=r["t"] and box["mid"]==r["mid"] and r["target"]>=box["high"]
    return dict(mondayReady=box["ready"],decision=r["t"],mondayHigh=box["high"],target=r["target"])


def evaluate(name,inputs,ref,info,batches,exe):
    raw,_,left,_,market,grid,weekly = inputs[:7]
    base,copies = chain.extend(raw,weekly,ref["parents"])
    assert copies==ref["copies"]
    chain.check_book(base,ref["accounts"],market,grid)
    queries = {}
    for b in batches:
        if b["period"]!=name:
            continue
        for r in b["rows"]:
            k = r["event"]
            if k not in ref["parents"] or "levels" not in r:
                continue
            box = mid.mac.fast.inside.levels(r["symbol"],b["start"])
            assert k not in queries and info[k]["box"]==box and info[k]["final"]==r["target"]
            queries[k] = query(r,box,ref["proof"][k])
    assert queries.keys()==ref["parents"].keys()
    keep = mid.native.invoke(exe,list(queries.values()))
    parents,proof = {},{}
    for (k,q),ok in zip(queries.items(),keep):
        upper = ref["proof"][k]["upper"]
        assert upper==info[k]["upper"] and ok==info[k]["at_high"]
        proof[k] = dict(q,keep=ok,upper=upper,beyond=q["target"]>upper)
        if ok:
            parents[k] = ref["parents"][k]
    record = chain.evaluate(name,raw,weekly,left,market,grid,parents)
    selected = mid.mac.pc.subset(weekly,set(parents))
    details = mid.mac.fast.details(record,selected,{k:info[k] for k in parents},market,grid)
    for label,acc in record["accounts"].items():
        old = ref["accounts"][label]
        acc.update(before=old["end"],before_dd=old["max_dd"],difference=acc["end"]-old["end"])
        for k,r in details[label]["rows"].items():
            before = ref["details"][label]["rows"][k]
            assert all(before[field]==v for field,v in r.items() if field not in ("status","net"))
            assert r["paid_high"]==r["paid_final"]
    return dict(record,details=details,proof=proof)


def main(root):
    out = root/"okx26-mac-middle-monday.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,_ = mid.mac.load(mid.union.ROOT,mid.union.SHA)
    old = p.archive(mid.prior.ROOT/"okx26-mac-cross-reclaim.json.gz",mid.prior.LEDGER)
    middle = p.archive(cal.INPUT,cal.DIGEST)
    assert all(old[k]==middle[k]==result[k] for k in ("risk","costs","versions"))
    assert middle["inputs"]==result["inputs"]+[mid.prior.LEDGER,mid.prior.base.LEDGER]
    batches = [b for doc,_ in mid.prior.base.cross.probe.inputs() for b in doc["batches"]]
    result.update(windows=chain.WINDOWS)
    result["inputs"].extend([mid.prior.LEDGER,cal.DIGEST])
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,RULE,cal.__file__,mid.__file__,
        mid.mac.__file__,mid.mac.fast.__file__,mid.mac.fast.inside.__file__,mid.prior.base.cross.probe.__file__,
        mid.native.__file__,chain.__file__,c.__file__])})
    with tempfile.TemporaryDirectory() as folder:
        exe = build(Path(folder))
        for name in chain.WINDOWS:
            ref = middle["periods"][name]
            info = old["periods"][name]["reference"]
            result["periods"][name] = evaluate(name,start(name),ref,info,batches,exe)
    a,b = [result["periods"][k]["proof"] for k in ("primary","recent")]
    common = [k for k in a.keys()&b.keys() if a[k]["decision"]==b[k]["decision"]]
    assert common and all(a[k]==b[k] for k in common)
    result["shared"] = len(common)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
