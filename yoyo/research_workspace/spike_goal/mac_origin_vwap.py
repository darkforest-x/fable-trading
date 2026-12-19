"""Use anchored M5 HLC3 VWAP on the original Mac plan origin and decision.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_origin_vwap <directory>
The query excludes the first tradable quote. Preserve native trade terms
and compute allocation from frozen Nautilus receipts, including matched times.
"""
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

import numpy as np

from . import after_m1 as chain
from . import capital as c
from . import mac_day_room as day
from . import observe as o

RULE = Path(__file__).with_name("radar")/"MacOriginVWAP.swift"


def build(tmp):
    bridge = tmp/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let query = try JSONDecoder().decode(MacOriginVWAP.self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(query.decisions))
""")
    binary = tmp/"vwap"
    subprocess.run(["swiftc","-O",str(RULE),str(bridge),"-o",str(binary)],check=True)
    return binary


def read(symbol,start,end,grid,market):
    """M5 open stamps with high, low, close and volume through the last required close."""
    path = o.RUNTIME/"full-history"/(symbol+".sqlite3")
    with sqlite3.connect(path.as_uri()+"?mode=ro",uri=True) as conn:
        rows = conn.execute("SELECT t,h,l,c,v FROM candles WHERE period='5m' AND t>=? AND t<? ORDER BY t",
                            (start,end)).fetchall()
    data = np.asarray(rows,dtype="<f8")
    assert len(data) and np.array_equal(data[:,0],np.arange(start,end,o.FIVE)),(symbol,start,end,len(data))
    assert np.isfinite(data).all() and np.all(data[:,1]>=data[:,3]) and np.all(data[:,2]<=data[:,3])
    assert np.all(data[:,2]>0) and np.all(data[:,4]>=0)
    left = int(np.searchsorted(grid,start+o.FIVE))
    right = int(np.searchsorted(grid,end,side="right"))
    j = (int(grid[left])-start)//o.FIVE-1
    compare = market[symbol][0][left:right]
    valid = np.isfinite(compare)
    assert valid.any() and np.array_equal(compare[valid],data[j:j+len(compare),3][valid])
    return data,dict(first=start,end=end,count=len(data),verified=int(valid.sum()),
                     sha256=hashlib.sha256(data.tobytes()).hexdigest())


def request(row,data):
    """Use only origin, direction and confirmed close. Never use the next price or exit."""
    origin,end = row["origin"],row["t"]
    assert origin%o.FIVE==end%o.FIVE==0 and origin<end and row["side"] in (-1,1)
    left,right = [(int(v)-int(data[0,0]))//o.FIVE for v in (origin,end)]
    assert 0<=left<right<=len(data) and data[left,0]==origin and data[right-1,0]+o.FIVE==end
    assert data[right-1,3]==row["close"]
    return dict(begin=left,end=right,side=row["side"])


def measure(q,data):
    """Positive balance means the last confirmed close is on the trade side of VWAP."""
    part = data[q["begin"]:q["end"]]
    price = float(part[-1,3])
    volume = math.fsum(part[:,4])
    delta = price-part[:,1:4]
    total = math.fsum((delta*part[:,4,None]).ravel())
    return dict(origin=int(part[0,0]),signal=int(part[-1,0])+o.FIVE,side=q["side"],close=price,
                bars=len(part),volume=volume,average=price-total/(3*volume) if volume else None,
                keep=total*q["side"]>0.)


def check(exe,data,asks,proof):
    payload = {k:data[:,i].tolist() for i,k in enumerate(("high","low","close","volume"),1)}
    payload["requests"] = list(asks.values())
    found = json.loads(subprocess.check_output([exe],input=json.dumps(payload,allow_nan=False).encode()))
    wanted = [proof[k]["keep"] for k in asks]
    assert found==wanted and all(type(v) is bool for v in found)


def evaluate(name,inputs,sources,exe):
    book,ref,market,grid = inputs
    actual = {t["event"]:t for t in book["tickets"] if not t["draw"]}
    rows = day.pace.rows(name,sources,actual.keys())
    groups = defaultdict(list)
    for k,r in rows.items():
        groups[r["symbol"]].append(k)
    meta,proof = {},{}
    clipped = 0
    for symbol,keys in sorted(groups.items()):
        start = min(rows[k]["origin"] for k in keys)
        end = max(rows[k]["t"] for k in keys)
        data,meta[symbol] = read(symbol,start,end,grid,market)
        queries = {k:request(rows[k],data) for k in keys}
        proof.update({k:measure(q,data) for k,q in queries.items()})
        check(exe,data,queries,proof)
        part = data[:len(data)//2]
        early = {k:request(rows[k],part) for k,q in queries.items() if q["end"]<=len(part)}
        if early:
            assert all(q==queries[k] and measure(q,part)==proof[k] for k,q in early.items())
            check(exe,part,early,proof)
        clipped += len(early)
    day.pace.reconcile(name,actual,rows,grid,market)
    rec = day.peer.audit(name,book,ref,market,grid,proof)
    day.stopped.classify(book,ref,rec)
    return dict(rec,metadata=meta,clipped=clipped)


def main(root):
    out = root/"okx26-mac-origin-vwap.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,sources = day.load()
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,RULE,day.__file__])})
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
