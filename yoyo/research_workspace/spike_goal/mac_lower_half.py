"""Reconstruct the Dec 17 ETH lower-half M2-A pattern on the six-clock V3 book.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_lower_half <directory>
Decision inputs end at confirmation, before the next executable quote. The
separate path description reads native exits and is never sent to selection.
"""
from pathlib import Path
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_half_follow as scope
from . import mac_watch_own_cloud as runner
from . import observe as o
from . import peers as p

source,early,policy = runner.source,runner.early,runner.policy
mid = source.clocks.mid
PREFIX = "LowerHalf/"


def inside(q):
    """Keep the lower edge. A midpoint close belongs to the prior upper-half rule."""
    assert q["ready"]<=q["crossing"]-o.QUARTER and q["crossing"]<q["decision"]
    assert 0<q["bottom"]<q["upper"] and q["mid"]==(q["bottom"]+q["upper"])*.5
    assert q["keep"]==(q["close"]>=q["mid"])
    return q["close"]>=q["bottom"] and not q["keep"]


def signals(name,book,market,grid,watches,exe):
    items = [t for t in book["tickets"] if source.clocks.weekly(t)]
    votes = source.checks(items,watches,market,grid,exe)
    cut = int(grid[len(grid)//2])
    clipped = source.checks([t for t in items if t["time"]-o.FIVE<=cut],
                            {k:w for k,w in watches.items() if w["t"]<=cut},market,grid,exe)
    assert clipped=={k:v for k,v in votes.items() if v["decision"]<=cut}
    proof = {}
    for t in items:
        k = t["event"]
        at = int(grid[t["i"]-1])
        q = votes.get(k)
        assert k not in proof and (q is None or q["decision"]==at)
        proof[k] = dict(signal=at,symbol=t["symbol"],keep=q is not None and inside(q),box=q)
    return proof


def path(t,q,groups,market,grid):
    """Observe same-distance closes through the last exit bar and actual native targets."""
    k,s = t["event"],t["symbol"]
    entry = source.observation(t,q,market,grid)
    entry["levels"]["structure_mid"] = q["mid"]
    entry["hits"]["structure_mid"] = source.first_close(market[s][0],grid,t,q["mid"])
    arms = {}
    for name,group in groups.items():
        if k not in group:
            continue
        other = group[k]
        assert other["symbol"]==s and other["side"]==1
        data = dict(net_r=other["net_r"],final_limit=other["legs"][-1]["reason"]==4)
        if name.startswith("random"):
            data["hits"] = {key:source.first_close(market[s][0],grid,other,
                                other["price"]*(v/t["price"])) for key,v in entry["levels"].items()
                                if entry["hits"][key]!="already"}
        arms[name] = data
    return dict(entry=entry,arms=arms)


def evaluate(name,book,broad,market,grid,ref,paid,watches,exe,seat):
    run = scope.scoped(runner.evaluate,signals=signals,PREFIX=PREFIX)
    data = run(name,book,broad,market,grid,ref,paid,watches,exe,seat)
    groups = {k:{t["event"]:t for t in items} for k,items in chain.cc.groups(broad["tickets"])}
    assert groups["matched"].keys()==groups["random1"].keys()==groups["random2"].keys()
    paths = {k:path(groups["all"][k],v["box"],groups,market,grid)
             for k,v in data["proof"].items() if v["keep"]}
    origins = {(data["proof"][k]["symbol"],data["proof"][k]["box"]["crossing"]) for k in paths}
    assert all(k.removeprefix(PREFIX) in paths for k in data["selection"]["added"])
    return dict(data,observations=paths,independent_wicks=len(origins))


def main(root):
    out = root/"okx26-mac-lower-half.json.gz"
    if out.exists():
        raise FileExistsError(out)
    engine,broad,market,grid,rates,ref = early.load()
    _,(book,_,other,_,watches) = source.earlier()
    assert (grid==other).all()
    paid = early.payment(broad,market,grid,rates,ref)
    name = early.rec.NAME
    with tempfile.TemporaryDirectory() as directory:
        seat = policy.shadow.seat.build(Path(directory))
        exe = mid.build(Path(directory))
        periods = {name:evaluate(name,book,broad,market,grid,ref,paid,watches,exe,seat)}
        result,start = policy.weeks.watch.prior.baseline()
        original = p.archive(source.desk.history.SOURCE,source.desk.history.SHA)
        daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
        gates = p.archive(policy.shadow.SOURCE,policy.shadow.SHA)
        cross = source.audit.cross
        history = p.archive(cross.ROOT/"okx26-mac-first-cross-capital.json.gz",cross.LEDGER)
        for doc in (engine,original,daily,gates,history):
            assert all(result[k]==doc[k] for k in ("versions","risk","costs"))
        for name in chain.WINDOWS:
            base,_,broad,market,grid = start(name)
            book = policy.weeks.recover(base,broad,daily["periods"][name]["added"])
            paid = policy.shadow.labels(broad,gates["periods"][name]["full"]["proof"])
            watches = history["periods"][name]["observed"]
            periods[name] = evaluate(name,book,broad,market,grid,original["periods"][name],paid,watches,exe,seat)
    result.update(windows=source.WINDOWS,periods=periods,shared=source.audit.funds.day.peer.overlap(periods))
    result["inputs"].extend([early.SHA,early.VERIFIED,source.audit.CONTEXT,source.desk.history.SHA,
                             policy.weeks.SHA,policy.shadow.SHA,cross.LEDGER])
    files = [__file__,runner.__file__,source.__file__,source.audit.__file__,early.__file__,source.clocks.__file__,
             mid.__file__,mid.RULE,source.monday.__file__,scope.__file__,policy.__file__,policy.weeks.__file__,
             policy.shadow.__file__,policy.shadow.seat.__file__,policy.shadow.seat.RULE,chain.__file__,c.__file__]
    result["sources"].update({v.name:o.sha(v) for v in map(Path,files)})
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
