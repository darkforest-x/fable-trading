"""Use an earlier BTC or ETH daily recovery to admit subsequent V3 long plans.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_major_recovery <directory>
Only the daily source symbol changes. Existing native plans retain all terms.
Use the archived reservation and matched-account replay without changing gates.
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
watch = policy.weeks.watch
MAJORS = ("BTC-USDT-SWAP","ETH-USDT-SWAP")
PREFIX = "MajorWatch/"


def visible(lookup,s,signal):
    """Only today's closed watch, continuous across a coincident daily close."""
    day = signal//p.DAY*p.DAY
    modes = []
    for mode,value in sorted(lookup.get((s,day),{}).items()):
        if day==signal:
            previous = lookup.get((s,day-p.DAY),{}).get(mode)
            if not previous or any(value[k]!=previous[k] for k in ("key","origin","ready")):
                continue
        modes.append(mode)
    return modes


def evidence(items,lookup,grid):
    """A broad-pool plan is eligible only if its own market is not already covered."""
    rows = {}
    for t in items:
        if t["draw"]:
            continue
        k,s = t["event"],t["symbol"]
        at = int(grid[t["i"]-1])
        assert t["i"]>0 and at==t["time"]-o.FIVE and k not in rows
        candidate = t["side"]==1 and "V3" in k.split("/")
        native = visible(lookup,s,at) if candidate else []
        leaders = {}
        if candidate and not native:
            for leader in MAJORS:
                if leader!=s and (modes:=visible(lookup,leader,at)):
                    leaders[leader] = modes
        rows[k] = dict(signal=at,symbol=s,native=native,leaders=leaders,keep=bool(leaders))
    return rows


def signals(name,book,market,grid,lookup,original):
    """Cross-check every branch against the same-symbol observer on each anchor."""
    items = book["tickets"]
    proof = evidence(items,lookup,grid)
    assert watch.qualify(items,lookup,grid)==original
    assert {k:v["native"] for k,v in proof.items() if v["native"]}=={
        k:v["modes"] for k,v in original.items()}
    for leader in MAJORS:
        redirected = [dict(t,symbol=leader) for t in items if not t["draw"]]
        direct = watch.qualify(redirected,lookup,grid)
        actual = {k:v["leaders"][leader] for k,v in proof.items() if leader in v["leaders"]}
        assert actual=={k:v["modes"] for k,v in direct.items() if k not in original}
    cut = int(grid[len(grid)//2])
    prefix = evidence([t for t in items if t["time"]-o.FIVE<=cut],
                      {k:v for k,v in lookup.items() if k[1]<=cut},grid)
    assert prefix=={k:v for k,v in proof.items() if v["signal"]<=cut}
    return proof


def evaluate(name,book,broad,market,grid,ref,paid,feed,original,seat):
    run = scope.scoped(runner.evaluate,signals=signals,PREFIX=PREFIX)
    data = run(name,book,broad,market,grid,ref,paid,watch.calendar(feed),original,seat)
    if not data["selection"]["added"]:
        for k,v in data["accounts"].items():
            assert v["accepted"]==ref["accounts"][k]["accepted"] and v["end"]==v["previous"]
    return data


def main(root):
    out = root/"okx26-mac-major-recovery.json.gz"
    if out.exists():
        raise FileExistsError(out)
    engine,broad,market,grid,rates,ref = early.load()
    _,(book,_,other,_,_) = source.earlier()
    assert (grid==other).all()
    paid = early.payment(broad,market,grid,rates,ref)
    archive = early.rec.context
    feed = p.archive(archive.SOURCE,archive.SHA)["daily"]["watch"]
    name = early.rec.NAME
    with tempfile.TemporaryDirectory() as directory:
        seat = policy.shadow.seat.build(Path(directory))
        periods = {name:evaluate(name,book,broad,market,grid,ref,paid,feed,ref["daily"]["proof"],seat)}
        result,start = watch.prior.baseline()
        original = p.archive(source.desk.history.SOURCE,source.desk.history.SHA)
        daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
        gates = p.archive(policy.shadow.SOURCE,policy.shadow.SHA)
        assert daily["sources"]["mac_daily_watch.py"]==o.sha(Path(watch.__file__))
        for doc in (engine,original,daily,gates):
            assert all(result[k]==doc[k] for k in ("versions","risk","costs"))
        for name in chain.WINDOWS:
            base,_,broad,market,grid = start(name)
            prior = daily["periods"][name]
            book = policy.weeks.recover(base,broad,prior["added"])
            paid = policy.shadow.labels(broad,gates["periods"][name]["full"]["proof"])
            periods[name] = evaluate(name,book,broad,market,grid,original["periods"][name],
                                     paid,daily["daily"]["watch"],prior["proof"],seat)
    result.update(windows=source.WINDOWS,periods=periods,shared=source.audit.funds.day.peer.overlap(periods))
    result["inputs"].extend([early.SHA,early.VERIFIED,archive.SHA,source.audit.CONTEXT,
                             source.desk.history.SHA,policy.weeks.SHA,policy.shadow.SHA])
    files = [__file__,runner.__file__,source.__file__,source.audit.__file__,early.__file__,watch.__file__,
             scope.__file__,policy.__file__,policy.weeks.__file__,policy.shadow.__file__,policy.shadow.seat.__file__,
             policy.shadow.seat.RULE,chain.__file__,c.__file__]
    result["sources"].update({v.name:o.sha(v) for v in map(Path,files)})
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
