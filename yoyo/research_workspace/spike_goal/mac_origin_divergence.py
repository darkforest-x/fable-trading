"""Measure divergence from the native origin until the last observable M5 close.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_origin_divergence <directory>
Restore every nominal ticket, delayed quote and control from the validated
Mac union. The observer receives neither the eventual quote nor the outcome.
"""
from collections import defaultdict
from pathlib import Path
import hashlib
import subprocess
import sys
import tempfile

import numpy as np

from . import after_m1 as chain
from . import capital as c
from . import mac_day_room as day
from . import mac_origin_pullback as audit
from . import observe as o

RULE = Path(__file__).with_name("radar")/"MacOriginDivergence.swift"
BTC,ETH = "BTC-USDT-SWAP","ETH-USDT-SWAP"


def build(folder,rule=RULE):
    bridge = folder/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let values = try JSONDecoder().decode([TYPE].self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(values.map { $0.eligible }))
""".replace("TYPE",rule.stem))
    exe = folder/"observer"
    subprocess.run(["swiftc","-O",str(rule),str(bridge),"-o",str(exe)],check=True)
    return exe


def reference(s):
    return ETH if s==BTC else BTC


def history(items,origin,old_meta,market,grid):
    """Extend the registered M5 HLCV intervals by exactly the pre-origin mark and peer lookbacks."""
    times = defaultdict(list)
    for k,t in items.items():
        v = origin[k]
        assert v["side"]==t["side"] and v["signal"]==t["time"]-o.FIVE==grid[t["i"]-1]
        assert v["close"]==market[t["symbol"]][0][t["i"]-1]
        assert v["origin"]<v["signal"] and v["origin"]%o.FIVE==0
        for s in (t["symbol"],reference(t["symbol"])):
            times[s].extend([v["origin"]-o.FIVE,v["signal"]])
    assert items.keys()==origin.keys() and times.keys()==old_meta.keys()
    series,meta = {},{}
    for sym,span in sorted(times.items()):
        data,receipt = audit.source.read(sym,min(span),max(span),grid,market)
        saved = old_meta[sym]
        i,j = ((saved[key]-receipt["first"])//o.FIVE for key in ("first","end"))
        assert 0<i<j<=len(data) and data[i,0]==saved["first"] and data[j-1,0]+o.FIVE==saved["end"]
        assert hashlib.sha256(data[i:j].tobytes()).hexdigest()==saved["sha256"]
        series[sym],meta[sym] = data,receipt
    return series,meta


def closes(data,origin,signal):
    """Inclusive M5 close path from the last mark before the origin candle to the signal."""
    left,right = [(v-int(data[0,0]))//o.FIVE for v in (origin,signal)]
    assert 0<left<right<=len(data)
    assert data[left-1,0]+o.FIVE==origin and data[right-1,0]+o.FIVE==signal
    return data[left-1:right,3]


def decide(side,own,benchmark):
    assert len(own)==len(benchmark)>=2 and side in (-1,1)
    query = dict(side=side,start=float(own[0]),close=float(own[-1]),
                 referenceStart=float(benchmark[0]),referenceClose=float(benchmark[-1]))
    signed = side*(own[-1]-own[0])
    index = side*(benchmark[-1]-benchmark[0])
    return query,bool(signed>0 and index<=0)


def evaluate(name,inputs,before,exe,*,rule=decide):
    book,ref,market,grid = inputs
    items = {t["event"]:t for t in book["tickets"] if not t["draw"]}
    original = before["proof"]
    series,meta = history(items,original,before["metadata"],market,grid)
    proof,queries = {},{}
    def ask(k,t,values):
        s,v = t["symbol"],original[k]
        a,b = [closes(values[sym],v["origin"],v["signal"]) for sym in (s,reference(s))]
        assert len(a)==v["bars"]+1 and a[-1]==v["close"]
        q,keep = rule(v["side"],a,b)
        return q,dict(signal=v["signal"],origin=v["origin"],symbol=s,reference=reference(s),keep=keep,**q)
    for k,t in items.items():
        queries[k],proof[k] = ask(k,t,series)
    assert day.pool.native.invoke(exe,list(queries.values()))==[v["keep"] for v in proof.values()]
    cut = grid[len(grid)//2]
    prefix = {s:a[a[:,0]+o.FIVE<=cut] for s,a in series.items()}
    early = [k for k,v in proof.items() if v["signal"]<=cut]
    for k in early:
        assert ask(k,items[k],prefix)==(queries[k],proof[k])
    assert day.pool.native.invoke(exe,[queries[k] for k in early])==[proof[k]["keep"] for k in early]
    record = day.peer.audit(name,book,ref,market,grid,proof)
    day.stopped.classify(book,ref,record)
    return dict(record,metadata=meta,clipped=len(early))


def run(root,slug,module,swift,rule):
    path = root/("okx26-"+slug+".json.gz")
    if path.exists():
        raise FileExistsError(path)
    result,start,prior = audit.load()
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,module,swift,audit.__file__,
                audit.source.__file__,day.pool.native.__file__,o.__file__,c.__file__,chain.__file__])})
    result.update(swift_version=subprocess.check_output(["swiftc","--version"],text=True))
    with tempfile.TemporaryDirectory() as folder:
        exe = build(Path(folder),swift)
        for name in chain.WINDOWS:
            result["periods"][name] = evaluate(name,start(name),prior["periods"][name],exe,rule=rule)
    result["shared"] = day.peer.overlap(result["periods"])
    assert result["shared"]==prior["shared"]
    with path.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    run(Path(sys.argv[1]),"mac-origin-divergence",__file__,RULE,decide)
