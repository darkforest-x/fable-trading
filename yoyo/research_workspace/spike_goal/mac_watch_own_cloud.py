"""Admit already executable plans that agree with a live same-coin weekly M3.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_watch_own_cloud <directory>
M3 is context only. The unmodified Mac candidate supplies entry and exit terms.
Use original source priority, virtual seats and prior published settlement labels.
"""
from collections import Counter
from pathlib import Path
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_own_m3 as cloud
from . import mac_watch_midpoint as source
from . import observe as o
from . import peers as p

PREFIX = "LiveM3/"
early = source.early
policy = source.policy


def query(t,name,feed,grid):
    """Take the last closed same-symbol weekly M15 radar, including disappearance."""
    at,s = int(grid[t["i"]-1]),t["symbol"]
    assert at==t["time"]-o.FIVE and not t["draw"]
    q = cloud.query(name,feed,s,t["side"],at)
    if q["clock"] is None:
        assert q["vote"]=="." and at<q["ready"]+o.QUARTER
    else:
        week = cloud.pace.week_window(at)
        b = feed["packets"][feed["windows"][name][week["week"]]]
        count = (at-q["ready"])//o.QUARTER
        assert count>0 and q["clock"]==q["ready"]+count*o.QUARTER
        assert q["vote"]==b["states"][s][:count][-1]
    return q


def signals(name,book,market,grid,feed,exe):
    actual = {t["event"]:t for t in book["tickets"] if not t["draw"]}
    requests = {k:query(t,name,feed,grid) for k,t in actual.items()}
    decisions = cloud.old.invoke(exe,list(requests.values()))
    proof = {}
    for (k,q),agree in zip(requests.items(),decisions):
        symbol = actual[k]["symbol"]
        assert agree==cloud.check(q,symbol,market,grid)
        # Missing M3 is neutral to the earlier veto but cannot initiate an addition.
        keep = agree and q["vote"]!="."
        assert keep==(q["vote"]==("+" if q["direction"]==1 else "-"))
        proof[k] = dict(q,keep=keep,symbol=symbol)
    assert proof.keys()==actual.keys()
    cut = grid[len(grid)//2]
    partial = [v for v in requests.values() if v["signal"]<=cut]
    assert cloud.old.invoke(exe,partial)==[v["keep"] or v["vote"]=="." for v in proof.values() if v["signal"]<=cut]
    return proof


def evaluate(name,book,broad,market,grid,ref,funding,feed,exe,seat):
    original = policy.shadow.labels(book,ref["proof"])
    before = source.ledger(book,original,market,grid,seat)
    for k,v in before.items():
        for field in ("end","accepted","max_dd","virtual","stress_with_reservation","components"):
            assert v[field]==ref["accounts"][k][field]
    evidence = signals(name,broad,market,grid,feed,exe)
    keys = {k for k,v in evidence.items() if v["keep"]}
    full,selection = source.audit.append(book,broad,keys,PREFIX)
    added = set(selection["added"])
    assert {v.removeprefix(PREFIX) for v in added}<=keys
    eligible = original | {v for v in added if v.removeprefix(PREFIX) in funding}
    after = source.ledger(full,eligible,market,grid,seat)
    model = {t["event"]:t["model"] for t in full["tickets"] if not t["draw"]}
    for label,a in after.items():
        prior = before[label]
        effect = chain.effect(prior,a,added)
        assert abs(effect["delta"]-effect["net"]+effect["lost"]-effect["freed"]-effect["resized"])<1.e-6
        accepted = [v for v in a["accepted"] if v["event"] in added]
        a.update(previous=prior["end"],previous_dd=prior["max_dd"],migration=effect,
                 new_models=dict(Counter(model[v["event"]] for v in accepted)))
    a = after["all"]
    print(name,len(keys),len(added),a["migration"]["added"],round(a["max_dd"]*100,2),
          [round(v["end"],2) for v in after.values()],flush=True)
    return dict(accounts=after,proof=evidence,selection=selection,paid_additions=len(eligible-original))


def main(root):
    out = root/"okx26-mac-watch-own-cloud.json.gz"
    if out.exists():
        raise FileExistsError(out)
    engine,broad,market,grid,rates,ref = early.load()
    _,(book,_,other,_,_) = source.earlier()
    assert (grid==other).all()
    paid = early.payment(broad,market,grid,rates,ref)
    data = p.archive(early.rec.SOURCE,source.audit.CONTEXT)
    packets = {b["feed_sha"]:b for b in data["peers"]["batches"]}
    name = early.rec.NAME
    feed = dict(packets=packets,windows={name:{b["week"]:k for k,b in packets.items()}})
    with tempfile.TemporaryDirectory() as directory:
        exe = cloud.build(Path(directory))
        seat = policy.shadow.seat.build(Path(directory))
        periods = {name:evaluate(name,book,broad,market,grid,ref,paid,feed,exe,seat)}
        result,start = source.desk.watch.prior.baseline()
        original = p.archive(source.desk.history.SOURCE,source.desk.history.SHA)
        daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
        gates = p.archive(policy.shadow.SOURCE,policy.shadow.SHA)
        peers = p.archive(cloud.old.old.BASE/"okx26-peer-cloud.json.gz",cloud.old.old.VOTES)
        assert peers["native"]["engines"]==cloud.pace.radar.ENGINES
        for archive in (engine,original,daily,gates):
            assert all(result[k]==archive[k] for k in ("versions","risk","costs"))
        for name in chain.WINDOWS:
            base,_,broad,market,grid = start(name)
            book = policy.weeks.recover(base,broad,daily["periods"][name]["added"])
            paid = policy.shadow.labels(broad,gates["periods"][name]["full"]["proof"])
            periods[name] = evaluate(name,book,broad,market,grid,original["periods"][name],paid,peers,exe,seat)
    result.update(windows=source.WINDOWS,periods=periods,shared=source.audit.funds.day.peer.overlap(periods))
    result["inputs"].extend([early.SHA,early.VERIFIED,source.audit.CONTEXT,source.desk.history.SHA,policy.weeks.SHA,
                             policy.shadow.SHA,cloud.old.old.VOTES])
    files = [__file__,source.__file__,source.audit.__file__,early.__file__,cloud.__file__,cloud.RULE,
             cloud.old.__file__,cloud.old.peer.__file__,cloud.inside.__file__,policy.__file__,policy.weeks.__file__,
             policy.shadow.__file__,policy.shadow.seat.__file__,policy.shadow.seat.RULE,chain.__file__,c.__file__]
    result["sources"].update({v.name:o.sha(v) for v in map(Path,files)})
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
