"""Mark the last open plan on each peer at each six-clock Mac confirmation.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_marked_votes <directory>
Signed PnL direction is audited against isolated native account marks. Unfunded
observers have no seat. A settled leg contributes only after its closing bar.
"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import chart_attainable as hull
from . import mac_open_votes as original
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-open-votes-okx26-20261219-v1"/"okx26-mac-open-votes.json.gz"
SHA = "ca62e6a877e7bf44fe96cb1135c0f517a153a59991933fe01b741ba6382f9ea9"
RULE = Path(__file__).with_name("radar")/"MacMarkedVotes.swift"
day = original.day


def build(tmp):
    main = tmp/"main.swift"
    main.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let inputs = try JSONDecoder().decode([MacMarkedVotes].self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(inputs.map { $0.counts }))
""")
    exe = tmp/"marked"
    subprocess.run(["swiftc","-O",str(RULE),str(main),"-o",str(exe)],check=True)
    return exe


def facts(t,at,market):
    """Visible entry, accrued funding and completed half-leg receipts through this M5 close."""
    i = t["i"]
    assert i<at<t["last"]
    prices,rates = market[t["symbol"]]
    assert t["price"]==prices[i]
    closed = [leg["net"] for leg in t["legs"] if leg["j"]<=at]
    assert len(closed)<2
    carry = (prices[i+1:at+1]*rates[i+1:at+1]).sum()
    return dict(side=t["side"],open=2-len(closed),settled=sum(closed)*t["risk"],
                change=float(prices[at]-prices[i]-carry),cost=(c.TAKER+c.SLIP)*t["price"])


def inspect(items,market,grid,exe,baseline=None):
    live,paths,proof,asks = {},{},{},[]
    tickets = {t["event"]:t for t in items}
    split = int(grid[len(grid)//2])
    prefix = 0
    for e in original.messages(items,grid):
        k = e["event"]
        if e["kind"]==0:
            live.pop(k)
        elif e["kind"]==2:
            live[k] = e
        else:
            if baseline is not None:
                assert original.vote(live,e)==baseline[k]
            at = tickets[k]["i"]-1
            peers = {}
            for q in sorted(live.values(),key=lambda r:(-r["time"],-r["score"],r["event"])):
                assert q["time"]<e["time"]==grid[at]
                if q["symbol"]!=e["symbol"]:
                    peers.setdefault(q["symbol"],q["event"])
            payload = []
            signs = []
            for key in peers.values():
                t = tickets[key]
                v = facts(t,at,market)
                payload.append(v)
                if key not in paths:
                    paths[key] = hull.signed(t,market,grid)
                # The native path is a check only. Only as-of scalars are passed to Swift.
                observed = float(paths[key][at-t["i"]])
                accounted = v["settled"]+v["open"]*(v["side"]*v["change"]-v["cost"])
                units = min(c.RISK/t["risk"],c.CAP/t["price"])
                assert abs(observed-accounted*units/2)<1.e-10
                signs.append(t["side"]*((observed>0)-(observed<0)))
            asks.append(dict(side=e["side"],peers=payload))
            prefix += e["time"]<=split
            up,down = signs.count(1),signs.count(-1)
            proof[k] = dict(signal=e["time"],side=e["side"],up=up,down=down,flat=signs.count(0),
                            keep=e["side"]*(up-down)>0)
    def run(queries):
        data = json.dumps(queries,allow_nan=False).encode()
        return json.loads(subprocess.check_output([exe],input=data))
    votes = run(asks)
    assert votes==[[v["up"],v["down"],v["flat"],int(v["keep"])] for v in proof.values()]
    assert run(asks[:prefix])==votes[:prefix]
    return proof,prefix


def evaluate(name,inputs,prior,exe):
    book,ref,market,grid = inputs
    old = prior["proof"]
    before = day.peer.q.pc.subset(book,{k for k,v in old.items() if v["keep"]})
    chain.check_book(before,prior["accounts"],market,grid)
    actual = [t for t in book["tickets"] if not t["draw"]]
    proof,prefix = inspect(actual,market,grid,exe,old)
    assert proof.keys()==old.keys()
    result = day.peer.audit(name,book,ref,market,grid,proof)
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    other = chain.cap.downside(book["tickets"],alt)
    downside = [t for t in other if not t["draw"]]
    if any(a is not b for a,b in zip(actual,downside)):
        check,_ = inspect(downside,market,grid,exe)
    else:
        check = proof
    assert check.keys()==proof.keys()
    stressed = [t for t in other if check[t["event"]]["keep"]]
    for label,rows in chain.cc.groups(stressed):
        account = result["accounts"][label]
        replay = c.allocate(rows,market,grid)
        previous = prior["accounts"][label]
        account.update(change_from_open=chain.effect(previous,account,set()),
                       previous=previous["end"],previous_dd=previous["max_dd"],
                       adverse={k:replay[k] for k in ("end","max_dd","trades")})
    if name=="recent":
        a = result["accounts"]["all"]
        net = {t["event"]:t["net"] for t in a["accepted"]}
        misses = dict(a["skips"])
        result["eth"] = {k:dict(v,net=net.get(k),status=misses.get(k,"paid" if v["keep"] else "filtered"))
                         for k,v in proof.items() if "/ETH-USDT-SWAP/2026-12-14/M2-A/" in k
                         and 1797436800000<=v["signal"]<1797523200000}
    return dict(result,prefix=prefix,changed=sum(v["keep"]!=old[k]["keep"] for k,v in proof.items()),
                adverse_changes=sum(v["keep"]!=check[k]["keep"] for k,v in proof.items()))


def main(root):
    out = root/"okx26-mac-marked-votes.json.gz"
    if out.exists():
        raise FileExistsError(out)
    previous = p.archive(SOURCE,SHA)
    result,start,_ = day.m.restore(day.pool.LEDGER)
    assert all(result[k]==previous[k] for k in ("costs","risk","versions"))
    assert previous["sources"][Path(original.__file__).name]==o.sha(Path(original.__file__))
    assert {k:tuple(v) for k,v in previous["windows"].items()}==chain.WINDOWS
    result.update(windows=chain.WINDOWS,swift=subprocess.check_output(["swiftc","--version"],text=True))
    result["inputs"].append(SHA)
    files = [__file__,RULE,original.__file__,original.prior.__file__,day.__file__,day.peer.__file__,
             day.peer.q.__file__,day.m.five.stats.__file__,chain.__file__,chain.mk.__file__,chain.cc.__file__,
             chain.fv.__file__,chain.cap.__file__,chain.rc.__file__,hull.__file__,hull.e.__file__,c.__file__]
    result["sources"].update({v.name:o.sha(v) for v in map(Path,files)})
    with tempfile.TemporaryDirectory() as tmp:
        exe = build(Path(tmp))
        for name in chain.WINDOWS:
            result["periods"][name] = evaluate(name,start(name),previous["periods"][name],exe)
    result["shared"] = day.peer.overlap(result["periods"])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
