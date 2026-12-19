"""Move only the weekly confirmation clock of the M15 reclaim account.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_reclaim_first <directory>
The first executable plan within its origin quarter wins before consulting
the structural watch. A rejected first arrival cannot be retried later.
"""
from collections import Counter
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import early_mac_capital as mac
from . import early_week_capital as week
from . import mac_cross_reclaim as base
from . import mac_reclaim_weeks as prior
from . import mac_union as union
from . import observe as o
from . import peers as p

RULE = Path(__file__).with_name("radar")/"MacReclaimFirst.swift"


def build(folder):
    main = folder/"main.swift"
    main.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let values = try JSONDecoder().decode([MacReclaimFirst].self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(values.map { $0.eligible }))
""")
    exe = folder/"gate"
    subprocess.run(["swiftc","-O",str(RULE),str(main),"-o",str(exe)],check=True)
    return exe


def query(row,w):
    """Use only the closed confirmation, the known pre-wick low and its readiness clock."""
    assert row["side"]==1 and row["model"]=="M2-A" and row["arm"]=="V3"
    assert row["symbol"]==w["symbol"] and row["week"]==w["week"]
    step = (o.QUARTER,o.FIVE)[row["source"]]
    return dict(step=step,ready=w["ready"],crossing=w["t"],decision=row["t"],
                bottom=w["bottom"],close=row["close"])


def load():
    result,opening,past = mac.load(union.ROOT,union.SHA)
    fixed = p.archive(prior.ROOT/"okx26-mac-cross-reclaim.json.gz",prior.LEDGER)
    crossed = p.archive(base.ROOT/"okx26-mac-first-cross-capital.json.gz",base.LEDGER)
    early = p.archive(chain.HIST/"okx26-early-week-capital.json.gz",mac.mid.EARLY)
    latest = p.archive(chain.study.BASE,chain.study.PRIOR)
    for d in (fixed,crossed,early,latest):
        assert all(d[k]==result[k] for k in ("risk","versions","costs"))
    assert base.LEDGER in fixed["inputs"] and fixed["inputs"][:len(result["inputs"])]==result["inputs"]
    assert {k:tuple(v) for k,v in fixed["windows"].items()}==chain.WINDOWS
    late = mac.lower.sources(result)
    data = {**early["periods"],**latest["periods"]}
    result.update(windows=chain.WINDOWS)
    result["inputs"].extend([prior.LEDGER,base.LEDGER])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,RULE,prior.__file__,week.__file__,
            chain.first.__file__,base.__file__,base.cross.earlier.__file__,base.native.__file__,mac.__file__,
            mac.fast.__file__,chain.__file__,chain.cc.__file__,chain.cap.__file__,c.__file__])})
    def start(name):
        a,b,left,_,market,grid,chart = opening(name)[:7]
        ref = fixed["periods"][name]
        old,copies = chain.extend(a,chart,ref["parents"])
        assert copies==ref["copies"]
        chain.check_book(old,ref["accounts"],market,grid)
        feeds = past if name in early["periods"] else late
        selected,removed = week.plans(feeds,name)
        picks = data[name]["picks"]
        assert {t["event"]:t["source"] for t in selected}==picks
        assert {t["event"] for t in b["tickets"] if not t["draw"]}==picks.keys()
        watch = crossed["periods"][name]["observed"]
        return a,b,left,market,grid,ref,watch,selected,removed
    return result,start


def evaluate(name,inputs,exe):
    a,b,left,market,grid,ref,watch,selected,removed = inputs
    linked,aliases = base.cross.earlier.links(watch,b)
    rows = {r["event"]:r for r in selected}
    probes = {k:query(rows[k],watch[w]) for k,w in linked.items()}
    votes = base.native.invoke(exe,list(probes.values()))
    parents = {}
    for k,vote in zip(probes,votes):
        r,q = rows[k],probes[k]
        i = int(grid.searchsorted(q["decision"]))
        price = float(market[r["symbol"]][0][i])
        assert grid[i]==r["t"]==r["entry_time"]-o.FIVE and price==q["close"]
        assert q["crossing"]<r["t"] and q["ready"]<=q["crossing"]-o.QUARTER
        assert vote==(price>=q["bottom"])
        if vote:
            parents[k] = linked[k]
    info = mac.fast.references(name,[[dict(period=name,rows=selected)]],dict.fromkeys(parents,0),
              dict(tickets=list(watch.values())),b,parents,clocks=("first",))
    for k,rec in info.items():
        rec["clock"] = ("15m","5m")[rows[k]["source"]]
        if rec["clock"]=="15m":
            assert rec==ref["reference"][k]
    record = chain.evaluate(name,a,b,left,market,grid,parents)
    stats = mac.fast.details(record,mac.pc.subset(b,set(parents)),info,market,grid)
    for label,v in record["accounts"].items():
        previous = ref["accounts"][label]
        v.update(standard=previous["end"],standard_dd=previous["max_dd"],delta=v["end"]-previous["end"])
    by_clock = Counter(v["clock"] for v in info.values())
    print(name,len(linked),by_clock,round(record["accounts"]["all"]["delta"],2),flush=True)
    return dict(record,reference=info,probes=probes,aliases=aliases,details=stats,
                by_clock=dict(by_clock),excluded=removed)


def main(root):
    out = root/"okx26-mac-reclaim-first.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = load()
    with tempfile.TemporaryDirectory() as tmp:
        exe = build(Path(tmp))
        for name in chain.WINDOWS:
            result["periods"][name] = evaluate(name,start(name),exe)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
