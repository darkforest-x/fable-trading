"""Gate all Mac M1-M4 sources by closed 24h peer performance in the order direction.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_relative_day <directory>
Use the desk lookback, all warm symbols including BTC, and no returns after the
decision. Keep the original priority, matched draws and admission clock.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import after_m1 as chain
from . import capital as c
from . import capacity
from . import mac_cloud_change as native
from . import mac_quality as q
from . import mac_strong_m4 as m
from . import observe as o
from . import peers as p

LEDGER = "593c65136d22459cee17bd972c2643b0c2744277e744e55c16a19d2dabd2ddeb"
RULE = Path(__file__).with_name("radar")/"MacRelativeDay.swift"


def build(tmp):
    bridge = tmp/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let inputs = try JSONDecoder().decode([MacRelativeDay].self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(inputs.map { $0.eligible }))
""")
    exe = tmp/"rank"
    subprocess.run(["swiftc","-O",str(RULE),str(bridge),"-o",str(exe)],check=True)
    return exe


def observe(t,peers,prices,grid):
    """Compare close[i] / close[i-288] at the last signal close, excluding self."""
    i,s,side = t["i"]-1,t["symbol"],t["side"]
    assert i>=288 and grid[i]==t["time"]-o.FIVE and grid[i]-grid[i-288]==p.DAY
    assert s in peers and len(set(peers))==len(peers)>1 and side in (-1,1)
    ratios = {}
    for sym in peers:
        a,z = float(prices[sym][i-288]),float(prices[sym][i])
        assert 0<a<np.inf and 0<z<np.inf
        ratios[sym] = z/a
    own = ratios.pop(s)
    query = dict(own=own,side=side,peers=list(ratios.values()))
    prefix = {sym:prices[sym][i-288:i+1] for sym in peers}
    clipped = {k:float(a[-1])/float(a[0]) for k,a in prefix.items()}
    assert clipped.pop(s)==own and clipped==ratios
    margins = sorted(side*(own-r) for r in clipped.values())
    wins = sum(d>0 for d in margins)
    keep = margins[(len(margins)-1)//2]>0
    return query,dict(symbol=s,side=side,own=own,signal=int(grid[i]),others=len(margins),wins=wins,keep=keep)


def vote(name,tickets,market,grid,source,exe):
    prices = {s:v[0] for s,v in market.items()}
    first = source["first"]
    start,end = chain.WINDOWS[name]
    peers,extra,proof,queries = {},{},{},[]
    for t in tickets:
        if t["draw"]:
            continue
        week = m.pace.week_window(t["time"]-o.FIVE)["start"]
        if week not in peers:
            known = set(capacity.available(first,week))
            peers[week] = [s for s in source["symbols"] if s in known]
            for s in peers[week]:
                if s in prices:
                    continue
                left = max(start,p.ready(first[s]["5m"]))
                frame,extra[s] = c.bars(s,left,end)
                offset = (left-start)//o.FIVE
                assert np.array_equal(frame.index.as_unit("ms").asi8,grid[offset:])
                prices[s] = np.pad(frame.close.values,(offset,0),constant_values=np.nan)
        assert t["event"] not in proof
        query,proof[t["event"]] = observe(t,peers[week],prices,grid)
        queries.append(query)
    assert native.invoke(exe,queries)==[v["keep"] for v in proof.values()]
    return proof,extra


def main(root):
    out = root/"okx26-mac-relative-day.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,source = m.restore(LEDGER)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,RULE,m.__file__,q.__file__,
                               m.five.stats.__file__,native.__file__,capacity.__file__,chain.__file__])})
    with tempfile.TemporaryDirectory() as folder:
        exe = build(Path(folder))
        for name in chain.WINDOWS:
            book,ref,market,grid = start(name)
            proof,extra = vote(name,book["tickets"],market,grid,source,exe)
            keep = {k for k,v in proof.items() if v["keep"]}
            trial = q.audit(name,book,ref,market,grid,keep)
            cell = m.five.stats.cell(book["tickets"],keep)
            result["periods"][name] = dict(trial,proof=proof,extra=extra,standalone=cell)
    a,b = [result["periods"][name]["proof"] for name in ("primary","recent")]
    common = {k for k in a.keys()&b.keys() if a[k]["signal"]==b[k]["signal"]}
    assert common and all(a[k]==b[k] for k in common)
    result["shared"] = len(common)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
