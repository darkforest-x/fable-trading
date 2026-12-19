"""Compare recent M5 realized variance to the prior part of the same day.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_volatility_expansion <directory>
Only the latest 289 completed closes through confirmation are used. No
post-signal quote. Hold all original account terms and control links fixed.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import after_m1 as chain
from . import capital as c
from . import mac_middle_month as mid
from . import mac_native_traps_capital as prior
from . import observe as o
from . import peers as p

RULE = Path(__file__).with_name("radar")/"MacVolatilityExpansion.swift"
day = prior.day


def build(tmp):
    main = tmp/"main.swift"
    main.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let q = try JSONDecoder().decode([MacVolatilityExpansion].self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(q.map { $0.eligible }))
""")
    exe = tmp/"variance"
    subprocess.run(["swiftc","-O",str(RULE),str(main),"-o",str(exe)],check=True)
    return exe


def query(t,prices,grid):
    """Compare disjoint sums of squared log returns at i-1 over 12 and 276 M5 bars."""
    i = t["i"]-1
    assert i>=288 and grid[i]==t["time"]-o.FIVE
    values = prices[i-288:i+1]
    assert len(values)==289 and np.all(np.diff(grid[i-288:i+1])==o.FIVE)
    assert np.isfinite(values).all() and np.all(values>0)
    sq = np.log(values[1:]/values[:-1])**2
    past,hour = float(sq[:-12].mean()),float(sq[-12:].mean())
    return dict(closes=values.tolist()),dict(symbol=t["symbol"],signal=int(grid[i]),
                                            past=past,hour=hour,keep=hour>past)


def decisions(items,market,grid,exe):
    """Check both languages and truncate the input before the later quote."""
    proof,asks,early,clipped = {},[],[],[]
    cut = len(grid)//2
    for t in items:
        if t["draw"]:
            continue
        k,s = t["event"],t["symbol"]
        assert k not in proof
        q,v = query(t,market[s][0],grid)
        proof[k] = v
        asks.append(q)
        if v["signal"]<=grid[cut]:
            part,check = query(t,market[s][0][:cut+1],grid[:cut+1])
            assert part==q and check==v
            early.append(part)
            clipped.append(check["keep"])
    assert day.pool.native.invoke(exe,asks)==[x["keep"] for x in proof.values()]
    assert day.pool.native.invoke(exe,early)==clipped
    return proof,len(early)


def evaluate(name,book,ref,market,grid,exe):
    proof,n = decisions(book["tickets"],market,grid,exe)
    result = day.peer.audit(name,book,ref,market,grid,proof)
    day.stopped.classify(book,ref,result)
    if name=="recent":
        k = mid.ETH
        actual = result["accounts"]["all"]
        row = next((r for r in actual["accepted"] if r["event"]==k),None)
        status = "paid" if row else dict(actual["skips"])[k] if proof[k]["keep"] else "filtered"
        result["eth"] = dict(proof[k],status=status,net=row["net"] if row else None)
    return dict(result,clipped=n)


def main(root):
    out = root/"okx26-mac-volatility-expansion.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = prior.baseline()
    pool = p.archive(day.m.M5,day.pool.LEDGER)
    assert day.pool.LEDGER in result["inputs"]
    assert all(result[k]==pool[k] for k in ("versions","risk","costs"))
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,RULE,prior.__file__,day.__file__,
        mid.__file__,day.peer.__file__,day.stopped.__file__,day.stopped.blocks.__file__,day.pool.native.__file__,
        day.peer.q.__file__,day.m.five.stats.__file__,chain.__file__,c.__file__])})
    result["swift_version"] = subprocess.check_output(["swiftc","--version"],text=True)
    with tempfile.TemporaryDirectory() as folder:
        exe = build(Path(folder))
        for name in chain.WINDOWS:
            base,ref,broad,market,grid = start(name)
            core = evaluate(name,base,ref,market,grid,exe)
            full = evaluate(name,broad,pool["periods"][name]["accounts"],market,grid,exe)
            def identify(v):
                return v["symbol"],v["signal"]
            indexed = {identify(v):v for v in full["proof"].values()}
            assert all(v==indexed[identify(v)] for v in core["proof"].values())
            result["periods"][name] = dict(core=core,full=full)
    result["shared"] = {k:day.peer.overlap({n:d[k] for n,d in result["periods"].items()})
                        for k in ("core","full")}
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
