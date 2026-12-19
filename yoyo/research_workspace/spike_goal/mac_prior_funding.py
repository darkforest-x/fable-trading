"""Confirm direction using only the most recent strictly prior OKX settlement.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_prior_funding <directory>
A zero rate is an observed settlement. A missing tick is not a zero rate.
All funding inside actual positions still comes from original native tickets.
"""
from bisect import bisect_left
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_middle_month as mid
from . import mac_native_traps_capital as prior
from . import observe as o
from . import peers as p

RULE = Path(__file__).with_name("radar")/"MacPriorFunding.swift"
day = prior.day


def build(tmp):
    main = tmp/"main.swift"
    main.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let events = try JSONDecoder().decode([MacPriorFunding.Update].self, from: data)
var watcher = MacPriorFunding()
let answers = events.compactMap { watcher.observe($0) }
FileHandle.standardOutput.write(try JSONEncoder().encode(answers))
""")
    exe = tmp/"funding"
    subprocess.run(["swiftc","-O",str(RULE),str(main),"-o",str(exe)],check=True)
    return exe


def timeline(items,market,grid,fees,start):
    """Use actual settlement times in the window and verify the M5 funding vector."""
    events = []
    for s in sorted({t["symbol"] for t in items}):
        ticks = [(at,v) for at,v in fees[s]["ticks"] if start<=at<=grid[-1]]
        assert ticks and ticks[-1][0]==grid[-1]
        assert all(0<b[0]-a[0]<=8*3600000 for a,b in zip(ticks,ticks[1:]))
        for at,v in ticks:
            j = int(grid.searchsorted(at))
            assert grid[j]==at and math.isfinite(v)
            if math.isfinite(market[s][1][j]):
                assert market[s][1][j]==v
            events.append(dict(time=at,kind=1,symbol=s,rate=v))
    for t in items:
        if not t["draw"]:
            at = t["time"]-o.FIVE
            assert at==grid[t["i"]-1] and t["side"] in (-1,1)
            events.append(dict(time=at,kind=0,symbol=t["symbol"],side=t["side"],event=t["event"]))
    return sorted(events,key=lambda v:(v["time"],v["kind"]))


def replay(events,exe):
    """Bisect finalized ticks, independent of Swift streaming state."""
    history,proof = {},{}
    for v in events:
        if v["kind"]==1:
            history.setdefault(v["symbol"],[]).append((v["time"],v["rate"]))
    for q in events:
        if q["kind"]:
            continue
        k,s,stamp = q["event"],q["symbol"],q["time"]
        series = history.get(s,[])
        pos = bisect_left(series,(stamp,))
        at,rate = series[pos-1] if pos else (0,None)
        assert k not in proof and (rate is None or 0<stamp-at<=8*3600000)
        paid = rate is not None and q["side"]*rate<0
        proof[k] = dict(symbol=s,signal=stamp,side=q["side"],settlement=at,rate=rate,keep=paid)
    answers = json.loads(subprocess.check_output([exe],input=json.dumps(events,allow_nan=False).encode()))
    assert answers==[[v["settlement"],int(v["keep"])] for v in proof.values()]
    return proof


def evaluate(name,book,ref,market,grid,tape):
    keys = {t["event"] for t in book["tickets"] if not t["draw"]}
    proof = {t["event"]:tape[t["symbol"],t["time"]-o.FIVE,t["side"]]
             for t in book["tickets"] if not t["draw"]}
    assert len(proof)==len(keys)==ref["all"]["candidates"]
    record = day.peer.audit(name,book,ref,market,grid,proof)
    day.stopped.classify(book,ref,record)
    if name=="recent":
        a = record["accounts"]["all"]
        v = proof[mid.ETH]
        paid = next((r for r in a["accepted"] if r["event"]==mid.ETH),None)
        status = "paid" if paid else dict(a["skips"])[mid.ETH] if v["keep"] else "filtered"
        record["eth"] = dict(v,net=paid["net"] if paid else None,status=status)
    return dict(record,missing=sum(v["rate"] is None for v in proof.values()),
                zero=sum(v["rate"]==0 for v in proof.values()))


def main(root):
    out = root/"okx26-mac-prior-funding.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = prior.baseline()
    old,_,_,fees,rolling = chain.d.load()
    early = p.archive(chain.early.EARLY/"okx26-early-rates.json.gz",chain.early.RATES)["funding"]
    pool = p.archive(day.m.M5,day.pool.LEDGER)
    assert day.pool.LEDGER in result["inputs"]
    assert all(result[k]==old[k]==pool[k] for k in ("versions","risk","costs"))
    result["inputs"].extend([*old["inputs"],chain.early.RATES])
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,RULE,prior.__file__,day.__file__,
        mid.__file__,day.peer.__file__,day.stopped.__file__,day.stopped.blocks.__file__,
        day.peer.q.__file__,day.m.five.stats.__file__,chain.__file__,chain.d.__file__,c.__file__])})
    result["swift_version"] = subprocess.check_output(["swiftc","--version"],text=True)
    with tempfile.TemporaryDirectory() as folder:
        exe = build(Path(folder))
        for name in chain.WINDOWS:
            base,ref,broad,market,grid = start(name)
            rates = early if name in chain.early.history.WINDOWS else rolling["funding"] if name=="recent" else fees
            events = timeline(broad["tickets"],market,grid,rates,chain.WINDOWS[name][0])
            proof = replay(events,exe)
            cut = grid[len(grid)//2]
            part = replay([v for v in events if v["time"]<=cut],exe)
            assert part=={k:v for k,v in proof.items() if v["signal"]<=cut}
            tape = {(v["symbol"],v["signal"],v["side"]):v for v in proof.values()}
            core = evaluate(name,base,ref,market,grid,tape)
            full = evaluate(name,broad,pool["periods"][name]["accounts"],market,grid,tape)
            assert full["proof"]==proof
            result["periods"][name] = dict(core=core,full=full,clipped=len(part))
    result["shared"] = {k:day.peer.overlap({n:d[k] for n,d in result["periods"].items()})
                        for k in ("core","full")}
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
