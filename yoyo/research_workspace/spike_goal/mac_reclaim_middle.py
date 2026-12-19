"""Require a reclaimed structural midpoint on the M15 weekly M2-A decision.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_reclaim_middle <directory>
Freeze the original H1 box seen before the lower extension wick. The structural
midpoint is distinct from the V3 Monday midpoint and from the next quote.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import early_mac_capital as mac
from . import mac_cloud_change as native
from . import mac_reclaim_weeks as prior
from . import mac_union as union
from . import observe as o
from . import peers as p

RULE = Path(__file__).with_name("radar")/"MacReclaimMiddle.swift"


def build(tmp):
    bridge = tmp/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let probes = try JSONDecoder().decode([MacReclaimMiddle].self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(probes.map { $0.eligible }))
""")
    exe = tmp/"reclaim"
    subprocess.run(["swiftc","-O",str(RULE),str(bridge),"-o",str(exe)],check=True)
    return exe


def query(t,probe,w,info,market,grid):
    """Only frozen edges before the sweep and the last completed M5 close at confirmation."""
    j = t["i"]-1
    assert t["side"]==1 and t["model"]=="M2-A" and w["symbol"]==t["symbol"]
    assert probe["decision"]==info["decision"]==int(grid[j])==t["time"]-o.FIVE
    assert info["clock"]=="15m" and probe["decision"]%o.QUARTER==0
    assert probe["crossing"]==w["t"]==info["earlier"]<probe["decision"]
    assert probe["ready"]==w["ready"]<=w["t"]-o.QUARTER
    assert probe["bottom"]==w["bottom"]<w["upper"]==info["upper"]
    assert probe["close"]==market[t["symbol"]][0][j] and probe["close"]>=probe["bottom"]
    return dict(probe,upper=w["upper"])


def evaluate(name,inputs,base,watches,exe):
    raw,_,standing,_,market,grid,weekly = inputs[:7]
    old,copies = chain.extend(raw,weekly,base["parents"])
    assert copies==base["copies"]
    chain.check_book(old,base["accounts"],market,grid)
    tickets = {t["event"]:t for t in weekly["tickets"] if not t["draw"]}
    asks = {k:query(tickets[k],base["probes"][k],watches[v],base["reference"][k],market,grid)
            for k,v in base["parents"].items()}
    answers = native.invoke(exe,list(asks.values()))
    parents,proof = {},{}
    for (k,ask),keep in zip(asks.items(),answers):
        mid = (ask["bottom"]+ask["upper"])*.5
        assert keep==(ask["close"]>=mid)
        proof[k] = dict(ask,mid=mid,keep=keep)
        if keep:
            parents[k] = base["parents"][k]
    record = chain.evaluate(name,raw,weekly,standing,market,grid,parents)
    selected = mac.pc.subset(weekly,set(parents))
    info = {k:base["reference"][k] for k in parents}
    details = mac.fast.details(record,selected,info,market,grid)
    for label,acc in record["accounts"].items():
        old = base["accounts"][label]
        acc.update(before=old["end"],before_dd=old["max_dd"],difference=acc["end"]-old["end"])
        rows = details[label]["rows"]
        for k,r in rows.items():
            before = base["details"][label]["rows"][k]
            assert all(before[field]==v for field,v in r.items() if field not in ("status","net"))
    return dict(record,details=details,proof=proof)


def main(root):
    out = root/"okx26-mac-reclaim-middle.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,_ = mac.load(union.ROOT,union.SHA)
    old = p.archive(prior.ROOT/"okx26-mac-cross-reclaim.json.gz",prior.LEDGER)
    crossed = p.archive(prior.base.ROOT/"okx26-mac-first-cross-capital.json.gz",prior.base.LEDGER)
    assert all(old[k]==crossed[k]==result[k] for k in ("risk","costs","versions"))
    assert prior.base.LEDGER in old["inputs"] and union.LEDGER in old["inputs"]
    result.update(windows=chain.WINDOWS)
    result["inputs"].extend([prior.LEDGER,prior.base.LEDGER])
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,RULE,prior.__file__,prior.base.__file__,
        union.__file__,mac.__file__,mac.fast.__file__,native.__file__,chain.__file__,c.__file__])})
    with tempfile.TemporaryDirectory() as folder:
        exe = build(Path(folder))
        for name in chain.WINDOWS:
            watches = crossed["periods"][name]["observed"]
            result["periods"][name] = evaluate(name,start(name),old["periods"][name],watches,exe)
    a,b = [result["periods"][k]["proof"] for k in ("primary","recent")]
    common = [k for k in a.keys()&b.keys() if a[k]["decision"]==b[k]["decision"]]
    assert common and all(a[k]==b[k] for k in common)
    result["shared"] = len(common)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
