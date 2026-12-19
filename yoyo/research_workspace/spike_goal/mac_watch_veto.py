"""Veto only current opposing M3 votes on the pre-reservation daily watch book.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_watch_veto <directory>
Use a native prior M15 state at signal confirmation. Rebuild the Swift seat
stream after a veto. Controls inherit the signal decision but use their own
quotes and reservations. No exposure change or new fills are constructed.
"""
from math import fsum
from pathlib import Path
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_watch_own_cloud as prior
from . import observe as o
from . import peers as p

source,early,policy,cloud = prior.source,prior.early,prior.policy,prior.cloud
SOURCE = p.ROOT/"exp-spike-mac-watch-own-cloud-okx26-20261219-v1"/"okx26-mac-watch-own-cloud.json.gz"
SHA = "285b7bbc59c5e8c123d6d803db1e52c9a79d86681c2645c106dfa27d0e475279"


def decide(proof,archive):
    """Neutral retains the original signal. An aligned vote cannot add a plan."""
    def key(q):
        return q["symbol"],q["signal"],q["direction"]
    observed = {}
    for q in archive.values():
        assert observed.setdefault(key(q),q)==q
    result = {}
    for k,q in proof.items():
        assert q==observed[key(q)]
        vote = {".":0,"+":1,"-":-1}[q["vote"]]
        assert q["direction"] in (-1,1) and q["keep"]==(vote==q["direction"])
        result[k] = dict(q,keep=vote*q["direction"]>=0)
    return result


def effect(before,after,removed):
    """Separate blocked paid trades from changed allocation to unblocked orders."""
    impact = chain.effect(before,after,set())
    direct = [r for r in before["accepted"] if r["event"] in removed]
    assert {r["event"] for r in direct}==removed.intersection(impact["displaced"])
    assert not removed.intersection(impact["indirect"])
    won = [r["net"] for r in direct if r["net"]>0]
    lost = [r["net"] for r in direct if r["net"]<=0]
    assert abs(impact["delta"]+impact["lost"]-impact["freed"]-impact["resized"])<1.e-6
    return dict(impact,vetoed=len(direct),winners=len(won),foregone=fsum(won),avoided=-fsum(lost))


def evaluate(name,book,market,grid,ref,feed,archived,exe,seat):
    eligible = policy.shadow.labels(book,ref["proof"])
    assert sorted(eligible)==ref["eligible"]
    before = source.ledger(book,eligible,market,grid,seat)
    for k,a in before.items():
        for field in ("accepted","end","max_dd","components","stress_with_reservation","virtual","bound"):
            assert a[field]==ref["accounts"][k][field],(name,k,field)
    native = prior.signals(name,book,market,grid,feed,exe)
    proof = decide(native,archived)
    assert proof.keys()==ref["proof"].keys()
    keep = {k for k,v in proof.items() if v["keep"]}
    removed = set(proof)-keep
    chosen = source.pc.subset(book,keep)
    paid = source.ledger(chosen,eligible&keep,market,grid,seat)
    for label,a in paid.items():
        b = before[label]
        assert not any(r["event"] in removed for r in a["accepted"])
        a.update(previous=b["end"],previous_dd=b["max_dd"],migration=effect(b,a,removed))
    a = paid["all"]
    print(name,len(removed),a["migration"]["vetoed"],round(a["max_dd"]*100,2),
          [round(v["end"],2) for v in paid.values()],flush=True)
    return dict(proof=proof,removed=sorted(removed),accounts=paid)


def main(root):
    out = root/"okx26-mac-watch-veto.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(SOURCE,SHA)
    assert all(old["sources"][f.name]==o.sha(f) for f in map(Path,[prior.__file__,source.__file__,cloud.RULE,
               cloud.__file__,policy.__file__,c.__file__]))
    engine,(book,market,grid,ref,_) = source.earlier()
    data = p.archive(early.rec.SOURCE,source.audit.CONTEXT)
    packets = {b["feed_sha"]:b for b in data["peers"]["batches"]}
    name = early.rec.NAME
    feed = dict(packets=packets,windows={name:{b["week"]:k for k,b in packets.items()}})
    with tempfile.TemporaryDirectory() as directory:
        exe = cloud.build(Path(directory))
        seat = policy.shadow.seat.build(Path(directory))
        periods = {name:evaluate(name,book,market,grid,ref,feed,old["periods"][name]["proof"],exe,seat)}
        result,start = source.desk.watch.prior.baseline()
        original = p.archive(source.desk.history.SOURCE,source.desk.history.SHA)
        daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
        peers = p.archive(cloud.old.old.BASE/"okx26-peer-cloud.json.gz",cloud.old.old.VOTES)
        assert peers["native"]["engines"]==cloud.pace.radar.ENGINES
        for archive in (engine,original,daily,old):
            assert all(result[k]==archive[k] for k in ("versions","risk","costs"))
        for name in chain.WINDOWS:
            base,_,broad,market,grid = start(name)
            book = policy.weeks.recover(base,broad,daily["periods"][name]["added"])
            periods[name] = evaluate(name,book,market,grid,original["periods"][name],peers,
                                     old["periods"][name]["proof"],exe,seat)
    result.update(windows=source.WINDOWS,periods=periods,shared=source.audit.funds.day.peer.overlap(periods))
    result["inputs"] = old["inputs"]+[SHA]
    result["sources"] = dict(old["sources"])
    result["sources"][Path(__file__).name] = o.sha(Path(__file__))
    with out.open("xb") as f:
        f.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
