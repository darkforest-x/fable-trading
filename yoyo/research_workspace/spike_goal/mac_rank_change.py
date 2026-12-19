"""Test one-hour change in directional peer rank on the complete Mac signal set.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_rank_change <directory>
Compare P[-12] / P[-288] and P[0] / P[-288] on the identical warm roster,
where zero is the signal close. Retain original native receipts and controls.
"""
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace

from . import after_m1 as chain
from . import capital as c
from . import mac_half_follow as scope
from . import mac_opposing_stop as tags
from . import mac_relative_day as pool
from . import mac_relative_fade as prior
from . import observe as o
from . import peers as p

RULE = pool.RULE.with_name("MacRankChange.swift")


def build(tmp):
    bridge = tmp/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let requests = try JSONDecoder().decode([MacRankChange].self, from: data)
struct Decision: Encodable {
    let counts: [Int]
    let keep: Bool
}
let result = requests.map { Decision(counts: $0.counts, keep: $0.eligible) }
FileHandle.standardOutput.write(try JSONEncoder().encode(result))
""")
    exe = tmp/"rank-change"
    subprocess.run(["swiftc","-O",RULE,bridge,"-o",exe],check=True)
    return exe


def invoke(exe,queries):
    """Only three positive completed prices per instrument are visible in Swift."""
    rows = json.dumps(queries,allow_nan=False).encode()
    output = json.loads(subprocess.check_output([exe],input=rows))
    assert len(output)==len(queries)
    return output


def observe(t,peers,prices,grid):
    i,s,side = t["i"]-1,t["symbol"],t["side"]
    assert i>=288 and grid[i]==t["time"]-o.FIVE and grid[i]-grid[i-288]==p.DAY
    assert grid[i]-grid[i-12]==12*o.FIVE and side in (-1,1)
    assert len(peers)==len(set(peers))>1 and s in peers
    values = {}
    for sym in peers:
        a,b,z = (float(prices[sym][j]) for j in (i-288,i-12,i))
        assert all(math.isfinite(v) and v>0 for v in (a,b,z))
        values[sym] = dict(origin=a,hourAgo=b,signal=z)
    own = values.pop(s)
    q = dict(own=own,peers=list(values.values()),side=side)
    def wins(key):
        at = own[key]/own["origin"]
        return sum(side*(at-v[key]/v["origin"])>0 for v in values.values())
    before,now = wins("hourAgo"),wins("signal")
    row = dict(symbol=s,side=side,signal=int(grid[i]),others=len(values),before=before,wins=now,
               own=own["signal"]/own["origin"],keep=now>before)
    return q,row


def decide(name,book,market,grid,source,exe,original):
    """Verify both snapshots and exclude any effect of removing future bars."""
    expected,clipped = [],[]
    def checked(t,peers,prices,clock):
        q,v = observe(t,peers,prices,clock)
        old = original["proof"][t["event"]]
        assert all(v[k]==old[k] for k in ("signal","symbol","side","others","own","wins"))
        assert old["keep"]==(v["wins"]*2>v["others"])
        proof = dict(counts=[v["before"],v["wins"]],keep=v["keep"])
        expected.append(proof)
        if t["i"]<=len(clock)//2:
            prefix = {s:prices[s][:t["i"]] for s in peers}
            assert observe(t,peers,prefix,clock[:t["i"]])==(q,v)
            clipped.append((q,proof))
        return q,v
    def verify(exe,queries):
        outputs = invoke(exe,queries)
        assert outputs==expected
        return [v["keep"] for v in outputs]
    vote = scope.scoped(pool.vote,observe=checked,native=SimpleNamespace(invoke=verify))
    proof,extra = vote(name,book["tickets"],market,grid,source,exe)
    assert proof.keys()==original["proof"].keys() and extra==original["extra"]
    assert invoke(exe,[q for q,_ in clipped])==[v for _,v in clipped]
    return proof,extra,len(clipped)


def evaluate(name,inputs,source,exe,original):
    book,ref,market,grid = inputs
    proof,extra,clipped = decide(name,book,market,grid,source,exe,original)
    keep = {k for k,v in proof.items() if v["keep"]}
    result = pool.q.audit(name,book,ref,market,grid,keep)
    tags.classify(book,ref,result)
    for label,account in result["accounts"].items():
        old = original["accounts"][label]
        assert account["prior_end"]==old["prior_end"]
        account["majority"] = {k:old[k] for k in ("trades","win","end","max_dd")}
    newly = {k for k in keep if not original["proof"][k]["keep"]}
    actual = {v["event"]:v for v in result["accounts"]["all"]["accepted"]}
    paid = [v for k,v in actual.items() if k in newly]
    result.update(proof=proof,extra=extra,clipped=clipped,
                  gains=dict(candidates=len(newly),funded=len(paid),win=sum(v["net"]>0 for v in paid),
                             net=math.fsum(v["net"] for v in paid)))
    if name=="recent":
        skips = dict(result["accounts"]["all"]["skips"])
        eth = {k:dict(v,status=("filtered" if k not in keep else "paid" if k in actual else skips[k]),
                      net=actual[k]["net"] if k in actual else None)
               for k,v in proof.items() if v["symbol"]=="ETH-USDT-SWAP" and "/M2-A/" in k
               and 1797436800000<=v["signal"]<1797436800000+p.DAY}
        assert any(v["signal"]==1797469500000 for v in eth.values())
        result["eth"] = eth
    return result


def main(root):
    out = root/"okx26-mac-rank-change.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,source = pool.m.restore(pool.LEDGER)
    old = p.archive(prior.DAY,prior.PRIOR)
    assert all(result[k]==old[k] for k in ("inputs","versions","risk","costs"))
    result["inputs"].append(prior.PRIOR)
    files = [__file__,RULE,prior.__file__,scope.__file__,tags.__file__,tags.blocks.__file__,tags.peer.__file__,
             pool.__file__,pool.q.__file__,pool.capacity.__file__,pool.m.__file__,chain.__file__,
             chain.cc.__file__,chain.mk.__file__,chain.fv.__file__,c.__file__]
    result["sources"].update({v.name:o.sha(v) for v in map(Path,files)})
    result.update(windows=chain.WINDOWS,swift_version=subprocess.check_output(["swiftc","--version"],text=True))
    with tempfile.TemporaryDirectory() as tmp:
        exe = build(Path(tmp))
        for name in chain.WINDOWS:
            result["periods"][name] = evaluate(name,start(name),source,exe,old["periods"][name])
    result["shared"] = tags.peer.overlap(result["periods"])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
