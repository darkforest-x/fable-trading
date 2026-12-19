"""Supplement the daily watch book with V3 plans following a joint H1 sweep.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_joint_sweep <directory>
A mode can supersede its own earlier watch, including a previously shared
wick. Only original native V3 plans can produce an order or a random cohort.
"""
from bisect import bisect_left
from collections import defaultdict
from pathlib import Path
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_dual_wick as wick
from . import mac_half_follow as scope
from . import mac_watch_own_cloud as runner
from . import observe as o
from . import peers as p

source,policy = runner.source,runner.policy
PREFIX = "JointWick/"
MODES = ("single","dual")


def indexed(feed,cut=None):
    """Index first sweeps by the native NY week, never by future outcomes."""
    sides = []
    for mode in MODES:
        rows = defaultdict(dict)
        for w in feed[mode]["watches"].values():
            at = w["t"]
            if cut is not None and at>cut:
                continue
            table = rows[w["symbol"],w["week"]]
            assert at not in table and w["ready"]<=at-o.QUARTER
            table[at] = w
        sides.append({key:(sorted(v),v) for key,v in rows.items()})
    return sides


def latest(index,symbol,week,at):
    """Both most recent earlier points must agree. Do not seek older matches."""
    pair = []
    for table in index:
        times,values = table.get((symbol,week),([],{}))
        n = bisect_left(times,at)
        if not n:
            return None
        pair.append(values[times[n-1]])
    if pair[0]["t"]!=pair[1]["t"]:
        return None
    return wick.pair(*pair)


def decisions(items,grid,feed,cut=None):
    sides = indexed(feed,cut)
    proof = {}
    for t in items:
        if t["draw"]:
            continue
        k,s = t["event"],t["symbol"]
        at = int(grid[t["i"]-1])
        assert at==t["time"]-o.FIVE and t["i"]>0
        if cut is not None and at>cut:
            continue
        match = None
        if t["side"]==1 and "V3" in k.split("/"):
            week = source.clocks.prior.m.pace.week_window(at)["week"]
            assert "/V3/"+s+"/"+week+"/" in "/"+k
            match = latest(sides,s,week,at)
        assert k not in proof
        proof[k] = dict(signal=at,symbol=s,keep=match is not None,wick=match)
    return proof


def signals(name,book,market,grid,feed,unused):
    proof = decisions(book["tickets"],grid,feed)
    cut = int(grid[len(grid)//2])
    assert decisions(book["tickets"],grid,feed,cut)=={k:v for k,v in proof.items() if v["signal"]<=cut}
    expected = {(v["symbol"],v["t"]):v for v in wick.summarize([feed])["rows"]}
    for q in proof.values():
        if q["keep"]:
            w = q["wick"]
            assert expected[q["symbol"],w["t"]]==w and w["t"]<q["signal"]
    return proof


def main(root):
    out = root/"okx26-mac-joint-sweep.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = policy.weeks.watch.prior.baseline()
    original = p.archive(source.desk.history.SOURCE,source.desk.history.SHA)
    daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    gates = p.archive(policy.shadow.SOURCE,policy.shadow.SHA)
    dual = p.archive(wick.union.SOURCE,wick.union.DIGEST)
    assert dual["sources"]["mac_dual_middle_capital.py"]==o.sha(Path(wick.union.dual.__file__))
    for doc in (original,daily,gates,dual):
        assert all(result[k]==doc[k] for k in ("risk","versions","costs"))
        assert {k:tuple(v) for k,v in doc["windows"].items()}==chain.WINDOWS
    run = scope.scoped(runner.evaluate,signals=signals,PREFIX=PREFIX)
    with tempfile.TemporaryDirectory() as tmp:
        seat = policy.shadow.seat.build(Path(tmp))
        for name in chain.WINDOWS:
            base,_,broad,market,grid = start(name)
            book = policy.weeks.recover(base,broad,daily["periods"][name]["added"])
            paid = policy.shadow.labels(broad,gates["periods"][name]["full"]["proof"])
            result["periods"][name] = run(name,book,broad,market,grid,original["periods"][name],
                                         paid,dual["periods"][name],None,seat)
    result.update(windows=chain.WINDOWS,shared=source.audit.funds.day.peer.overlap(result["periods"]))
    result["inputs"].extend([source.desk.history.SHA,policy.weeks.SHA,policy.shadow.SHA,wick.union.DIGEST])
    files = [__file__,runner.__file__,source.__file__,source.audit.__file__,wick.__file__,wick.union.dual.__file__,
             scope.__file__,policy.__file__,policy.weeks.__file__,policy.shadow.__file__,policy.shadow.seat.__file__,
             policy.shadow.seat.RULE,chain.__file__,c.__file__]
    result["sources"].update({v.name:o.sha(v) for v in map(Path,files)})
    with out.open("xb") as f:
        f.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
