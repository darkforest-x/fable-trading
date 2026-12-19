"""Admit only leaders in the most recent hour's share of daily volume.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_volume_share <directory>
A single cross-sectional rank from closed M5 volume. Ranks and actual orders
share the same weekly universe. No consideration of other coins' later orders.
"""
import hashlib
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

import numpy as np

from . import after_m1 as chain
from . import capital as c
from . import mac_opposing_stop as stopped
from . import mac_relative_day as pool
from . import observe as o
from . import peers as p

RULE = Path(__file__).with_name("radar")/"MacVolumeShare.swift"


def build(tmp):
    bridge = tmp/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let probes = try JSONDecoder().decode([MacVolumeShare].self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(probes.map { $0.eligible }))
""")
    exe = tmp/"rank"
    subprocess.run(["swiftc","-O",str(RULE),str(bridge),"-o",str(exe)],check=True)
    return exe


def volumes(symbol,first,grid,market):
    """Align original local M5 open stamps and closes to the valuation grid; read v as recorded."""
    path = o.RUNTIME/"full-history"/(symbol+".sqlite3")
    left = max(int(grid[0])-o.FIVE,first["5m"])
    with sqlite3.connect(path.as_uri()+"?mode=ro",uri=True) as conn:
        rows = conn.execute("SELECT t,c,v FROM candles WHERE period='5m' AND t>=? AND t<? ORDER BY t",
                            (left,int(grid[-1]))).fetchall()
    data = np.asarray(rows,dtype="<f8")
    offset = int(grid.searchsorted(left+o.FIVE))
    assert len(data) and np.array_equal(data[:,0]+o.FIVE,grid[offset:])
    assert np.isfinite(data).all() and min(data[:,1])>0 and min(data[:,2])>=0
    if symbol in market:
        close = market[symbol][0]
        assert not np.isfinite(close[:offset]).any()
        mask = np.isfinite(close[offset:])
        assert mask.any() and np.array_equal(data[mask,1],close[offset:][mask])
    values = np.pad(data[:,2],(offset,0),constant_values=np.nan)
    meta = dict(first=left,n=len(data),zeros=int((data[:,2]==0).sum()),
                sha256=hashlib.sha256(data.tobytes()).hexdigest(),verified=symbol in market)
    return values,meta


def observe(symbol,peers,volume,i):
    """Trailing 12 and 288 M5 volumes ending at signal index i, inclusive."""
    assert i>=287 and len(set(peers))==len(peers)>=c.SLOTS and symbol in peers
    block = np.stack([volume[s][i-287:i+1] for s in peers])
    assert np.isfinite(block).all() and block.min()>=0
    hour,day = block[:,-12:].sum(axis=1),block.sum(axis=1)
    assert day.min()>0 and np.all(hour<=day)
    shares = hour/day
    pos = peers.index(symbol)
    ranking = np.argsort(-shares,kind="stable").tolist()
    rank = ranking.index(pos)+1
    query = dict(index=pos,hour=hour.tolist(),day=day.tolist(),seats=c.SLOTS)
    proof = dict(symbol=symbol,hour=float(hour[pos]),day=float(day[pos]),rank=rank,keep=rank<=c.SLOTS,
                 leaders=[peers[j] for j in ranking[:c.SLOTS]],others=len(peers)-1)
    return query,proof


def evaluate(name,inputs,source,exe):
    book,ref,market,grid = inputs
    weekly,series,metadata,proof,queries = {},{},{},{},{}
    for t in book["tickets"]:
        if t["draw"]:
            continue
        k,s,i = t["event"],t["symbol"],t["i"]-1
        assert grid[i]==t["time"]-o.FIVE and grid[i]-grid[i-288]==p.DAY
        week = pool.m.pace.week_window(int(grid[i]))["start"]
        if week not in weekly:
            known = pool.capacity.available(source["first"],week)
            weekly[week] = [x for x in source["symbols"] if x in known]
            for x in weekly[week]:
                if x not in series:
                    series[x],metadata[x] = volumes(x,source["first"][x],grid,market)
        assert k not in proof
        q,row = observe(s,weekly[week],series,i)
        queries[k] = q
        proof[k] = dict(row,signal=int(grid[i]))
    assert pool.native.invoke(exe,list(queries.values()))==[v["keep"] for v in proof.values()]
    cut = len(grid)//2
    clipped = {x:v[:cut+1] for x,v in series.items()}
    early = {}
    for k,v in proof.items():
        if v["signal"]<=grid[cut]:
            week = pool.m.pace.week_window(v["signal"])["start"]
            early[k],row = observe(v["symbol"],weekly[week],clipped,int(grid.searchsorted(v["signal"])))
            assert early[k]==queries[k] and dict(row,signal=v["signal"])==v
    assert pool.native.invoke(exe,list(early.values()))==[proof[k]["keep"] for k in early]
    record = stopped.peer.audit(name,book,ref,market,grid,proof)
    stopped.classify(book,ref,record)
    return dict(record,weekly=weekly,volumes=metadata,clipped=len(early))


def main(root):
    out = root/"okx26-mac-volume-share.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,source = pool.m.restore(pool.LEDGER)
    result.update(windows=chain.WINDOWS)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,RULE,pool.__file__,pool.native.__file__,
        pool.capacity.__file__,pool.m.__file__,stopped.__file__,stopped.peer.__file__,stopped.blocks.__file__,
        pool.m.five.stats.__file__,pool.q.__file__,chain.__file__,c.__file__])})
    with tempfile.TemporaryDirectory() as folder:
        exe = build(Path(folder))
        for name in chain.WINDOWS:
            result["periods"][name] = evaluate(name,start(name),source,exe)
    result["shared"] = stopped.peer.overlap(result["periods"])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
