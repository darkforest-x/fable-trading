"""Compare direction of published rate changes with the last-rate sign screen.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_funding_direction <directory>
Use the last three published settlement times and two realized rates per coin.
No same-close tick, price after confirmation or exit informs membership. Only
actual eligibility transfers to the original matched random order timestamps.
"""
from bisect import bisect_left
from collections import defaultdict
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_backward_capacity as earlier
from . import mac_prior_funding as prior
from . import mac_payer_shadow as shadow
from . import observe as o
from . import peer_cloud_capital as pc
from . import peers as p

RULE = Path(__file__).with_name("radar")/"MacFundingDirection.swift"
REFERENCE = p.ROOT/"exp-spike-mac-backward-capacity-okx26-20261219-v1"/"okx26-mac-backward-capacity.json.gz"
SHA = "cd5201d13587451cf4b095412e5d8ad5ccb23bcb572f3d67f127aa78f767f81d"
WINDOWS = {**earlier.rec.BASE.WINDOWS,**chain.WINDOWS}


def build(root):
    source = root/"main.swift"
    source.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let events = try JSONDecoder().decode([MacFundingDirection.Observation].self, from: data)
var observer = MacFundingDirection()
let answers = events.compactMap { observer.observe($0) }
FileHandle.standardOutput.write(try JSONEncoder().encode(answers))
""")
    exe = root/"direction"
    subprocess.run(["swiftc","-O",str(RULE),str(source),"-o",str(exe)],check=True)
    return exe


def replay(events,exe):
    """Independently locate the three strictly earlier ticks by binary search."""
    history,proof,expected = defaultdict(list),{},[]
    for row in events:
        if row["kind"]:
            history[row["symbol"]].append((row["time"],row["rate"]))
    for q in events:
        if q["kind"]:
            continue
        s,at,side,key = q["symbol"],q["time"],q["side"],q["event"]
        pos = bisect_left(history[s],(at,))
        ticks = history[s][max(0,pos-3):pos]
        valid = len(ticks)==3
        stamps = [v[0] for v in ticks] if valid else [0,0,0]
        sign = None
        if valid:
            (a,_),(b,x),(z,y) = ticks
            assert a<b<z<at
            left,right = y*(b-a),x*(z-b)
            sign = int(left>right)-int(left<right)
        assert key not in proof and side in (-1,1)
        keep = sign==side
        previous = bool(ticks and ticks[-1][1]*side>0)
        proof[key] = dict(signal=at,symbol=s,side=side,times=stamps,direction=sign,keep=keep,previous=previous)
        expected.append([*stamps,int(keep)])
    swift = json.loads(subprocess.check_output([exe],input=json.dumps(events,allow_nan=False).encode()))
    assert swift==expected
    return proof


def accounts(book,keys,market,grid):
    selected = pc.subset(book,keys)
    groups = dict(chain.cc.groups(selected["tickets"]))
    earlier.paired(groups)
    assert {t["event"] for t in groups["all"]}==keys
    alt = {chain.cap.key(t):t for t in selected["alternative"]}
    return {label:earlier.summary(chain.fv.value(items,alt,market,grid)) for label,items in groups.items()}


def evaluate(name,book,market,grid,rates,reference,exe):
    events = prior.timeline(book["tickets"],market,grid,rates,WINDOWS[name][0])
    proof = replay(events,exe)
    cut = grid[len(grid)//2]
    partial = replay([e for e in events if e["time"]<=cut],exe)
    assert partial=={k:v for k,v in proof.items() if v["signal"]<=cut}
    old = {k for k,v in proof.items() if v["previous"]}
    keep = {k for k,v in proof.items() if v["keep"]}
    baseline = accounts(book,old,market,grid)
    for label,ref in reference.items():
        assert all(ref[k]==v for k,v in baseline[label].items())
    actual = accounts(book,keep,market,grid)
    a = actual["all"]
    print(name,len(proof),len(keep),a["trades"],a["win"],round(a["max_dd"]*100,2),
          [round(v["end"],2) for v in actual.values()],flush=True)
    return dict(accounts=actual,baseline=baseline,proof=proof,clipped=len(partial),
                missing=sum(v["direction"] is None for v in proof.values()),
                flat=sum(v["direction"]==0 for v in proof.values()),retained=len(old & keep))


def main(root):
    out = root/"okx26-mac-funding-direction.json.gz"
    if out.exists():
        raise FileExistsError(out)
    early,book,market,grid,rates,_ = earlier.load()
    ref = p.archive(REFERENCE,SHA)
    assert earlier.SHA in ref["inputs"]
    first = {k:v["chronological"]["payer"] for k,v in ref["accounts"].items()}
    with tempfile.TemporaryDirectory() as tmp:
        exe = build(Path(tmp))
        data = {earlier.rec.NAME:evaluate(earlier.rec.NAME,book,market,grid,rates,first,exe)}
        result,start,_ = prior.day.m.restore(prior.day.pool.LEDGER)
        old,_,_,fees,rolling = chain.d.load()
        history = p.archive(chain.early.EARLY/"okx26-early-rates.json.gz",chain.early.RATES)["funding"]
        baseline = p.archive(shadow.SOURCE,shadow.SHA)
        assert all(result[k]==early[k]==old[k]==baseline[k]==ref[k] for k in ("costs","versions","risk"))
        assert baseline["sources"]["mac_prior_funding.py"]==o.sha(Path(prior.__file__))
        for name in chain.WINDOWS:
            pool,_,market,grid = start(name)
            rates = history if name in chain.early.history.WINDOWS else rolling["funding"] if name=="recent" else fees
            prev = baseline["periods"][name]["full"]
            row = evaluate(name,pool,market,grid,rates,prev["accounts"],exe)
            assert {k:v["keep"] for k,v in prev["proof"].items()}=={k:v["previous"] for k,v in row["proof"].items()}
            data[name] = row
    result.update(periods=data,windows=WINDOWS,shared=prior.day.peer.overlap(data),
                  swift=subprocess.check_output(["swiftc","--version"],text=True))
    result["inputs"].extend([*old["inputs"],chain.early.RATES,earlier.SHA,earlier.VERIFIED,SHA,shadow.SHA])
    files = [__file__,RULE,earlier.__file__,prior.__file__,pc.__file__,chain.d.__file__,chain.cc.__file__,
             chain.fv.__file__,prior.day.peer.__file__,chain.cap.__file__,c.__file__]
    result["sources"].update({v.name:o.sha(v) for v in map(Path,files)})
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
