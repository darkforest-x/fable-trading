"""Test prior independent plan profitability on the full Mac six-clock universe.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_prior_channel <directory>
Reuse signed Nautilus receipts. Only the previous fixed half's settled
isolated returns reach the observer. The terminal oracle is diagnostic only.
"""
from bisect import bisect_left
from collections import defaultdict
import json
from math import fsum, isfinite
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_watch_midpoint as source
from . import observe as o
from . import peers as p

early = source.early
exact = early.exact
day = source.audit.funds.day
RULE = Path(__file__).with_name("radar")/"MacPriorChannel.swift"


def build(folder):
    bridge = folder/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let rows = try JSONDecoder().decode([MacPriorChannel.Message].self, from: data)
var observer = MacPriorChannel()
let votes = rows.compactMap { observer.observe($0) }
FileHandle.standardOutput.write(try JSONEncoder().encode(votes))
""")
    exe = folder/"prior-channel"
    subprocess.run(["swiftc","-O",str(RULE),str(bridge),"-o",str(exe)],check=True)
    return exe


def channel(t):
    assert t["side"] in (-1,1) and "/" not in t["symbol"] and "/" not in t["model"]
    return f'{t["symbol"]}/{t["model"]}/{t["side"]}'


def snapshot(items,grid,begin,end):
    """Aggregate isolated net_r times risk at unit equity, one vote per settled real plan."""
    totals = defaultdict(list)
    seen = set()
    for t in items:
        assert not t["draw"] and t["event"] not in seen
        seen.add(t["event"])
        assert begin<=t["time"]-o.FIVE<t["time"]==grid[t["i"]]<grid[t["last"]]<=end
        assert t["last"]==max(v["j"] for v in t["legs"])
        assert t["price"]>0 and t["risk"]>0 and isfinite(t["net_r"])
        risk = min(c.RISK,c.CAP*t["risk"]/t["price"])
        totals[channel(t)].append(risk*t["net_r"])
    return {k:fsum(v) for k,v in totals.items()}


def decisions(signals,closed,exe):
    """Signals contain only an instrument, model subtype, side and confirmation timestamp."""
    keys = sorted(signals,key=lambda k:(signals[k]["signal"],k))
    cuts = sorted(closed)
    events = [dict(time=signals[k]["signal"],query=signals[k]["channel"]) for k in keys]
    last = events[-1]["time"]
    events.extend(dict(time=d,closed=closed[d]) for d in cuts if d<last)
    events.sort(key=lambda v:(v["time"],"closed" in v))

    def run(rows):
        return json.loads(subprocess.check_output([exe],input=json.dumps(rows,allow_nan=False).encode()))

    votes = run(events)
    assert len(votes)==len(keys)
    for i,v in enumerate(events):
        if "closed" in v and i and "query" in events[i-1]:
            assert run(events[:i])==votes[:sum("query" in a for a in events[:i])]
    proof = {}
    for k,allowed in zip(keys,votes):
        signal = signals[k]
        j = bisect_left(cuts,signal["signal"])
        cutoff = cuts[j-1] if j else None
        previous = closed.get(cutoff,{}).get(signal["channel"])
        assert allowed==(previous is not None and previous>0)
        proof[k] = dict(signal,cutoff=cutoff,previous=previous,allowed=allowed)
    return proof


def evaluate(book,market,grid,ref,closed,stress,exe):
    groups = dict(chain.cc.groups(book["tickets"]))
    early.paired(groups)
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    signals = {}
    for t in groups["all"]:
        at = int(grid[t["i"]-1])
        assert at==t["time"]-o.FIVE and t["event"] not in signals
        signals[t["event"]] = dict(signal=at,channel=channel(t))
    proof = decisions(signals,closed,exe)
    adverse = decisions(signals,stress,exe) if closed!=stress else proof
    keep = {k for k,v in proof.items() if v["allowed"]}
    worst = {k for k,v in adverse.items() if v["allowed"]}
    chosen = {k:[t for t in rows if t["event"] in keep] for k,rows in groups.items()}
    early.paired(chosen)
    accounts = {}
    for label,items in groups.items():
        baseline = early.summary(chain.fv.value(items,alt,market,grid))
        assert all(ref[label][k]==v for k,v in baseline.items())
        rows = chosen[label]
        current = chain.fv.value(rows,alt,market,grid)
        downside = chain.cap.downside([t for t in items if t["event"] in worst],alt)
        replay = c.allocate(downside,market,grid)
        stressed = {k:replay[k] for k in ("trades","end","max_dd")}
        if worst==keep:
            assert current["stress"]==stressed
        paths = {t["event"]:(exact.limit.hull.signed(t,market,grid),exact.limit.rank.exposure(t,market))
                 for t in rows}
        oracle = early.access.terminal(rows,paths,market,grid,label in ("all","matched"))
        oracle.pop("weekly",None)
        assert oracle["end"]>=max(current["end"],c.CAPITAL)-1.e-5
        accounts[label] = dict(baseline=baseline,filtered=early.summary(current),
                               adverse_both=stressed,hindsight_terminal_only=oracle)
    return dict(proof=proof,changed_in_stress=len(keep^worst),accounts=accounts)


def publish(name,book,grid,closed,stress):
    assert name!="recent"
    begin,end = source.WINDOWS[name]
    assert end not in closed and (not closed or max(closed)==begin)
    actual = [t for t in book["tickets"] if not t["draw"]]
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    closed[end] = snapshot(actual,grid,begin,end)
    stress[end] = snapshot(chain.cap.downside(actual,alt),grid,begin,end)
    return dict(plans=len(actual),channels=len(closed[end]),positive=sum(v>0 for v in closed[end].values()))


def main(root):
    out = root/"okx26-mac-prior-channel.json.gz"
    if out.exists():
        raise FileExistsError(out)
    engine,book,_,grid,_,_ = early.load()
    closed,stress = {},{}
    history = {early.rec.NAME:publish(early.rec.NAME,book,grid,closed,stress)}
    result,start = source.audit.baseline.baseline()
    pool = p.archive(day.m.M5,day.pool.LEDGER)
    assert day.pool.LEDGER in result["inputs"]
    assert all(engine[k]==pool[k]==result[k] for k in ("versions","risk","costs"))
    periods = {}
    with tempfile.TemporaryDirectory() as folder:
        exe = build(Path(folder))
        for name in chain.WINDOWS:
            _,_,book,market,grid = start(name)
            ref = pool["periods"][name]["accounts"]
            row = evaluate(book,market,grid,ref,closed,stress,exe)
            periods[name] = row
            if name!="recent":
                history[name] = publish(name,book,grid,closed,stress)
            a = row["accounts"]["all"]
            print(name,len(row["proof"]),a["filtered"]["candidates"],round(a["filtered"]["end"],2),
                  round(a["hindsight_terminal_only"]["end"],2),flush=True)
    result.update(periods=periods,history=history,windows=source.WINDOWS,shared=day.peer.overlap(periods),
                  swift=subprocess.check_output(["swiftc","--version"],text=True))
    result["inputs"].extend([early.SHA,early.VERIFIED,source.audit.CONTEXT,*engine["inputs"]])
    files = [__file__,RULE,source.__file__,early.__file__,early.rec.__file__,day.__file__,day.peer.__file__,
             early.access.__file__,exact.__file__,exact.limit.__file__,exact.limit.hull.__file__,
             exact.limit.rank.__file__,exact.cost.__file__,chain.__file__,chain.fv.__file__,c.__file__]
    result["sources"].update({v.name:o.sha(v) for v in map(Path,files)})
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
