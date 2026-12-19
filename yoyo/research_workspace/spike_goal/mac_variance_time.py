"""Test a pre-quote variance-based duration proxy in the Mac goal-pace rule.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_variance_time <directory>
Only the screening duration changes. Reuse both original legs and controls.
Never read exit times, funding, or the next quote to predict slot occupancy.
"""
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_swing_pool as source

day,chain,c,p,o = source.day,source.chain,source.c,source.p,source.o
pace = day.pace
RULE = pace.RULE.with_name("MacVarianceTime.swift")


def build(folder):
    main = folder/"main.swift"
    main.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let rows = try JSONDecoder().decode([MacVarianceTime].self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(rows.map { $0.decision }))
""")
    exe = folder/"variance-time"
    subprocess.run(["swiftc","-O",pace.RULE,RULE,main,"-o",exe],check=True)
    return exe


def ask(r,t,market,grid):
    """Native close and 289 completed closes ending exactly at the confirmation."""
    at = r["signal"]
    assert r["symbol"]==t["symbol"] and r["side"]==t["side"] and r["model"]==t["model"]
    i = t["i"]-1
    assert i>=288 and at==t["time"]-o.FIVE==grid[i] and np.all(np.diff(grid[i-288:i+1])==o.FIVE)
    closes = np.asarray(market[t["symbol"]][0][i-288:i+1])
    assert len(closes)==289 and np.isfinite(closes).all() and min(closes)>0 and closes[-1]==r["close"]
    plan = pace.query(dict(r,t=at),(at,at+day.days(at)*p.DAY))
    return dict(plan=plan,closes=closes.tolist())


def forecast(q):
    """Use squared log increments without drift adjustment or any fitted scale."""
    plan = q["plan"]
    prices = np.asarray(q["closes"])
    increments = np.log(prices[1:]/prices[:-1])
    variance = float(np.mean(increments**2))
    distance = abs(math.log(plan["stop"]/plan["close"])*math.log(plan["target"]/plan["close"]))
    maximum = plan["expiry"]-plan["signal"]-plan["delay"]
    span = maximum if not variance else min(maximum,max(1,math.ceil(distance/variance))*o.FIVE)
    baseline = pace.projection(plan)
    newer = pace.projection(dict(plan,expiry=plan["signal"]+plan["delay"]+span))
    assert 0<span<=maximum and (not baseline["keep"] or newer["keep"])
    return dict(signal=plan["signal"],baseline=baseline["keep"],full=baseline["full"],variance=variance,
                maximum=maximum,estimate=span,required=newer["required"],keep=newer["keep"])


def check(exe,queries,proof):
    expected = [[v["estimate"],int(v["baseline"]),int(v["keep"])] for v in proof]
    result = json.loads(subprocess.check_output([exe],input=json.dumps(queries,allow_nan=False).encode()))
    assert result==expected


def durations(items,proof,ids):
    """Post-selection calibration on original native plans only, not shifted controls."""
    cases = [t for t in items if t["event"] in ids]
    assert len(cases)==len(ids) and not any(t["draw"] for t in cases)
    if not cases:
        return dict(n=0)
    actual = np.asarray([(t["last"]-t["i"])*o.FIVE for t in cases],float)/3600000
    estimated = np.asarray([proof[t["event"]]["estimate"] for t in cases],float)/3600000
    maximum = np.asarray([proof[t["event"]]["maximum"] for t in cases],float)/3600000
    assert np.all((actual>0)&(actual<=maximum))
    return dict(n=len(cases),actual=float(actual.mean()),estimated=float(estimated.mean()),
                late=int((actual>estimated).sum()),mae=float(abs(actual-estimated).mean()),
                baseline_mae=float(abs(actual-maximum).mean()))


def evaluate(name,inputs,raw,exe):
    book,ref,market,grid = inputs
    actual = {t["event"]:t for t in book["tickets"] if not t["draw"]}
    assert actual.keys()==raw.keys()
    ids,proof,clipped = list(actual),{},0
    for offset in range(0,len(ids),384):
        keys = ids[offset:offset+384]
        queries = [ask(raw[k],actual[k],market,grid) for k in keys]
        current = [forecast(q) for q in queries]
        check(exe,queries,current)
        t = actual[keys[0]]
        s,j = t["symbol"],t["i"]
        assert queries[0]==ask(raw[keys[0]],t,{s:(market[s][0][:j],)},grid[:j])
        clipped += 1
        proof.update(zip(keys,current))
    fixed = {k for k,v in proof.items() if v["baseline"]}
    keep = {k for k,v in proof.items() if v["keep"]}
    assert fixed<=keep
    base = chain.measure(name,day.peer.q.pc.subset(book,fixed),market,grid)
    result = day.peer.audit(name,book,ref,market,grid,proof)
    day.stopped.classify(book,ref,result)
    for label,a in result["accounts"].items():
        before = base["accounts"][label]
        a["expansion"] = chain.effect(before,a,keep-fixed)
    def paid(row):
        return {t["event"] for t in row["accounts"]["all"]["accepted"]}
    stats = {label:durations(actual.values(),proof,keys) for label,keys in
             (("all",actual.keys()),("added",keep-fixed),("base_paid",paid(base)),("paid",paid(result)))}
    eth = {}
    if name=="recent":
        schedule = result["accounts"]["all"]
        for k,t in actual.items():
            if t["symbol"]=="ETH-USDT-SWAP" and t["model"]=="M2-A" and proof[k]["signal"]==1797469500000:
                status = "paid" if k in paid(result) else dict(schedule["skips"]).get(k,"excluded")
                eth[k] = dict(proof[k],status=status)
        assert eth
    return dict(result,baseline=base,forecast=stats,clipped=clipped,eth=eth)


def main(root):
    out = root/"okx26-mac-variance-time.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,_ = day.m.restore(day.pool.LEDGER)
    meta = p.archive(source.SOURCE,source.DIGEST)
    assert all(result[k]==meta[k] for k in ("versions","risk","costs"))
    assert {k:tuple(v) for k,v in meta["windows"].items()}==chain.WINDOWS
    for f in map(Path,[source.fields.__file__,day.__file__,pace.__file__,day.peer.__file__,c.__file__]):
        assert meta["sources"][f.name]==o.sha(f)
    result.update(windows=chain.WINDOWS,swift_version=subprocess.check_output(["swiftc","--version"],text=True))
    result["inputs"].append(source.DIGEST)
    files = [__file__,RULE,source.__file__,source.fields.__file__,day.__file__,pace.__file__,pace.RULE,
             day.radar.__file__,day.peer.q.__file__,day.peer.__file__,day.stopped.__file__,day.stopped.blocks.__file__,
             day.m.__file__,day.m.five.stats.__file__,chain.__file__,chain.cc.__file__,chain.mk.__file__,
             chain.fv.__file__,c.__file__]
    result["sources"].update({f.name:o.sha(f) for f in map(Path,files)})
    with tempfile.TemporaryDirectory() as tmp:
        exe = build(Path(tmp))
        for name in chain.WINDOWS:
            result["periods"][name] = evaluate(name,start(name),meta["periods"][name]["proof"],exe)
    result["shared"] = day.peer.overlap(result["periods"])
    assert result["shared"]==meta["shared"]
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
