"""Take subsequent Mac signals while another same-side runner is still open.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_live_runner <directory>
The original standalone plans are observed in parallel regardless of funding.
Only target-one fills and second-leg retirements can affect the listener.
"""
from collections import defaultdict
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_peer_first_exit as peer
from . import mac_relative_day as pool
from . import mac_strong_m4 as m
from . import observe as o

RULE = Path(__file__).with_name("radar")/"MacLiveRunner.swift"


def build(tmp):
    bridge = tmp/"main.swift"
    bridge.write_text("""import Foundation
let payload = FileHandle.standardInput.readDataToEndOfFile()
let input = try JSONDecoder().decode([MacLiveRunner.Update].self, from: payload)
var watcher = MacLiveRunner()
let votes = input.compactMap { watcher.observe($0) }
FileHandle.standardOutput.write(try JSONEncoder().encode(votes))
""")
    exe = tmp/"runner"
    subprocess.run(["swiftc","-O",str(RULE),str(bridge),"-o",str(exe)],check=True)
    return exe


def messages(items,grid):
    """Each exit appears only at its own five-minute close. Never reveal the future last bar."""
    rows = []
    for t in items:
        if t["draw"]:
            continue
        data = {k:t[k] for k in ("symbol","event","side")}
        signal = int(grid[t["i"]-1])
        assert signal+o.FIVE==t["time"] and t["side"] in (-1,1)
        rows.append(dict(data,time=signal,kind=2))
        parts = {leg["key"].rsplit("/",1)[1]:leg for leg in t["legs"]}
        assert parts.keys()=={"0","1"}
        a,b = parts["0"],parts["1"]
        assert t["i"]<a["j"]<=b["j"]
        assert all(t["time"]<=leg["exit_time"]<=grid[leg["j"]] for leg in parts.values())
        if a["reason"]==4:
            assert abs(a["exit_price"]-t["targets"][0])<1.e-8
            rows.append(dict(data,time=int(grid[a["j"]]),kind=0))
        rows.append(dict(data,time=int(grid[b["j"]]),kind=1))
    return sorted(rows,key=lambda v:(v["time"],v["kind"],v["event"]))


def verify(rows,exe):
    active,proof = defaultdict(dict),{}
    for row in rows:
        group = active[row["symbol"],row["side"]]
        k,at = row["event"],row["time"]
        if row["kind"]==0:
            assert k not in group
            group[k] = at
        elif row["kind"]==1:
            group.pop(k,None)
        else:
            assert k not in group and k not in proof and all(t<=at for t in group.values())
            proof[k] = dict(signal=at,prior=dict(group),keep=bool(group))
    actual = json.loads(subprocess.check_output([exe],input=json.dumps(rows).encode()))
    assert actual==[v["keep"] for v in proof.values()]
    return proof


def evaluate(name,book,ref,market,grid,exe):
    raw = messages(book["tickets"],grid)
    proof = verify(raw,exe)
    cut = grid[len(grid)//2]
    prefix = verify([x for x in raw if x["time"]<=cut],exe)
    assert prefix=={k:v for k,v in proof.items() if v["signal"]<=cut}
    rec = peer.audit(name,book,ref,market,grid,proof)
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    other = [alt.get(chain.cap.key(t),t) for t in book["tickets"]]
    secondary = verify(messages(other,grid),exe)
    assert proof.keys()==secondary.keys()
    changed = sorted(k for k,v in proof.items() if v["keep"]!=secondary[k]["keep"])
    if changed:
        chosen = [t for t in other if secondary[t["event"]]["keep"]]
        rec["alternate"] = {k:c.allocate(group,market,grid) for k,group in chain.cc.groups(chosen)}
    return dict(rec,clipped=len(prefix),changed=changed)


def main(root):
    out = root/"okx26-mac-live-runner.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,_ = m.restore(pool.LEDGER)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,RULE,peer.__file__,peer.q.__file__,
                      pool.__file__,m.__file__,m.five.stats.__file__,chain.__file__,c.__file__])})
    with tempfile.TemporaryDirectory() as folder:
        exe = build(Path(folder))
        for name in chain.WINDOWS:
            result["periods"][name] = evaluate(name,*start(name),exe)
    result["shared"] = peer.overlap(result["periods"])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
