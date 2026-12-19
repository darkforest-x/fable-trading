"""Other coins' still-open plans observed strictly before each Mac signal.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_peer_marks <directory>
Read only completed 5m marks and visible entry/retirement messages. These
hypothetical plans do not reserve funds. Their prices determine a direction,
not an execution or net result. Original Nautilus receipts settle the book.
"""
from collections import Counter
from itertools import groupby
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_goal_pace as pace
from . import mac_quality as q
from . import observe as o
from . import peers as p

RULE = Path(__file__).with_name("radar")/"MacPeerMarks.swift"
ETH = "Weekly/V3/ETH-USDT-SWAP/2026-12-14/M2-A/1797469200"


def build(folder):
    bridge = folder/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let asks = try JSONDecoder().decode([MacPeerMarks].self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(asks.map { $0.eligible }))
""")
    binary = folder/"marks"
    subprocess.run(["swiftc","-O",str(RULE),str(bridge),"-o",str(binary)],check=True)
    return binary


def messages(items,grid):
    """Only fields observable at the respective clock. No future price in a query."""
    for t in items:
        key,i = t["event"],t["i"]
        assert not t["draw"] and grid[i]==t["time"]==grid[i-1]+o.FIVE
        assert i<t["last"]==max(u["j"] for u in t["legs"])
        assert all(t["time"]<=u["exit_time"]<=grid[u["j"]] for u in t["legs"])
        yield i-1,1,key,dict(symbol=t["symbol"],signal=int(grid[i-1]),side=t["side"])
        yield i,2,key,dict(symbol=t["symbol"],time=t["time"],side=t["side"],entry=t["price"],score=t["score"])
        yield t["last"],0,key,None


def stream(events,market):
    """Retire closed plans first, read the signal, then add same-clock quotes."""
    live,asks,evidence = {},{},{}
    for idx,group in groupby(sorted(events),key=lambda a:a[0]):
        marks = {}
        for _,kind,k,payload in group:
            if kind==0:
                del live[k]
            elif kind==2:
                assert k not in live and payload["entry"]==market[payload["symbol"]][0][idx]
                live[k] = payload
            else:
                assert kind==1 and k not in asks
                side,sym = payload["side"],payload["symbol"]
                if side not in marks:
                    latest = {}
                    for peer,v in sorted(live.items(),key=lambda x:(-x[1]["time"],-x[1]["score"],x[0])):
                        if v["side"]==side:
                            latest.setdefault(v["symbol"],(peer,v))
                    marks[side] = latest
                peers,winners,values = [],[],[]
                for coin,(peer,v) in sorted(marks[side].items()):
                    if coin==sym:
                        continue
                    close = float(market[coin][0][idx])
                    assert v["time"]<payload["signal"] and close>0 and v["entry"]>0
                    peers.append(peer)
                    if side*(close-v["entry"])>0:
                        winners.append(peer)
                    values.append(dict(symbol=coin,side=side,time=v["time"],entry=v["entry"],close=close))
                asks[k] = dict(payload,peers=values)
                evidence[k] = dict(signal=payload["signal"],peers=peers,positive=winners,
                                   keep=2*len(winners)>len(peers))
    return asks,evidence


def verify(items,market,grid,exe):
    events = list(messages(items,grid))
    asks,proofs = stream(events,market)
    assert len(asks)==len(items)
    decisions = pace.native.invoke(exe,list(asks.values()))
    assert decisions==[v["keep"] for v in proofs.values()]
    # Check an independently truncated stream with future marks removed.
    cut = len(grid)//2
    prefix = [x for x in events if x[0]<=cut]
    early,records = stream(prefix,{s:(t[0][:cut+1],) for s,t in market.items()})
    assert early=={k:v for k,v in asks.items() if v["signal"]<=grid[cut]}
    assert records=={k:proofs[k] for k in early}
    return proofs,len(early)


def main(root):
    out = root/"okx26-mac-peer-marks.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening = pace.load()
    result.update(windows=chain.WINDOWS)
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,RULE,pace.__file__,
                              q.__file__,pace.native.__file__,chain.__file__,chain.fv.__file__,c.__file__])})
    with tempfile.TemporaryDirectory() as tmp:
        exe = build(Path(tmp))
        for name in chain.WINDOWS:
            book,prior,market,grid = opening(name)
            items = [t for t in book["tickets"] if not t["draw"]]
            proof,checked = verify(items,market,grid,exe)
            ids = {k for k,v in proof.items() if v["keep"]}
            rec = q.audit(name,book,prior,market,grid,ids)
            stats = Counter("empty" if not v["peers"] else "admit" if v["keep"] else "reject" for v in proof.values())
            assert sum(stats.values())==prior["all"]["candidates"]
            result["periods"][name] = dict(rec,counts=dict(stats),evidence=proof,clipped=checked)
            print(name,stats,checked,flush=True)
    a,b = [result["periods"][n]["evidence"] for n in ("primary","recent")]
    start = pace.week_window(chain.WINDOWS["recent"][0])["expires"]
    shared = [k for k in a.keys()&b.keys() if a[k]["signal"]==b[k]["signal"]>=start]
    assert shared and all(a[k]==b[k] for k in shared)
    result["shared"] = len(shared)
    print("shared",len(shared),"ETH",b[ETH]["keep"],len(b[ETH]["peers"]),len(b[ETH]["positive"]))
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
