"""Require signed midpoint recovery on the unchanged latest-extension reversal set.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_extension_middle <directory>
Only the earlier box and the current decision mark enter the new test. The
prior source and control allocations must match exactly before comparison.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_cloud_change as native
from . import mac_last_extension as side
from . import observe as o
from . import peers as p

RULE = Path(__file__).with_name("radar")/"MacExtensionMiddle.swift"
FILE = p.ROOT/"exp-spike-mac-last-extension-okx26-20261219-v1"/"okx26-mac-last-extension.json.gz"
SHA = "c260eda019feee94bb81796a96afce3812c505a8345b4cfc41939051261b4a59"


def build(folder):
    bridge = folder/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let inputs = try JSONDecoder().decode([MacExtensionMiddle].self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(inputs.map { $0.eligible }))
""")
    exe = folder/"recovery"
    subprocess.run(["swiftc","-O",str(RULE),str(bridge),"-o",str(exe)],check=True)
    return exe


def query(t,link,observed,market,grid):
    """Look up the last completed M5 close at the signal, never the next quote."""
    j = t["i"]-1
    signal = link["signal"]
    assert j>=0 and grid[j]==signal==t["time"]-o.FIVE
    assert t["side"]==link["side"] and link["keep"] and not t["draw"]
    (parent,direction), = link["latest"].items()
    wick = observed[parent]
    assert direction==t["side"] and wick["symbol"]==t["symbol"]
    assert wick["ready"]<=wick["t"]-o.QUARTER and wick["t"]==link["at"]<signal
    assert wick["week"]==side.m.pace.week_window(signal)["week"]
    assert 0<wick["bottom"]<wick["upper"]
    px = float(market[t["symbol"]][0][j])
    assert 0<px<float("inf")
    return dict(signal=signal,side=direction,ready=wick["ready"],crossing=wick["t"],
                bottom=wick["bottom"],upper=wick["upper"],close=px)


def evaluate(name,inputs,lo,hi,prior,exe):
    full,_,market,grid = inputs
    ids = {k for k,v in prior["proof"].items() if v["keep"]}
    base = side.peer.q.pc.subset(full,ids)
    chain.check_book(base,prior["accounts"],market,grid)
    observations = {**lo,**hi}
    assert len(observations)==len(lo)+len(hi)==prior["observations"]
    asks = {t["event"]:query(t,prior["proof"][t["event"]],observations,market,grid)
            for t in base["tickets"] if not t["draw"]}
    assert asks.keys()==ids
    proof = {}
    for (k,q),vote in zip(asks.items(),native.invoke(exe,list(asks.values()))):
        mid = (q["upper"]+q["bottom"])/2
        assert vote==(q["side"]*(q["close"]-mid)>=0.)
        proof[k] = dict(q,mid=mid,keep=vote)
    data = side.peer.audit(name,base,prior["accounts"],market,grid,proof)
    for label,a in data["accounts"].items():
        assert a["bound"]["peak"]<=prior["accounts"][label]["bound"]["peak"]+1.e-5
    prefix = {k:q for k,q in asks.items() if q["signal"]<=grid[len(grid)//2]}
    assert native.invoke(exe,list(prefix.values()))==[proof[k]["keep"] for k in prefix]
    return dict(data,clipped=len(prefix))


def main(root):
    out = root/"okx26-mac-extension-middle.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,lo,hi = side.load()
    old = p.archive(FILE,SHA)
    assert all(old[k]==result[k] for k in ("inputs","risk","costs","versions"))
    assert old["sources"]["mac_last_extension.py"]==o.sha(Path(side.__file__))
    result["inputs"].append(SHA)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,RULE,native.__file__,side.__file__,
                                                         side.peer.q.pc.__file__,chain.fv.__file__])})
    with tempfile.TemporaryDirectory() as tmp:
        exe = build(Path(tmp))
        for name in chain.WINDOWS:
            result["periods"][name] = evaluate(name,start(name),lo[name]["observed"],hi[name]["observed"],
                                                old["periods"][name],exe)
    result["shared"] = side.peer.overlap(result["periods"])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
