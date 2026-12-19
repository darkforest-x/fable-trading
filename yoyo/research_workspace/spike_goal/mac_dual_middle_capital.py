"""Replace only the H1 observer in the M15 M2-A reclaim supplement.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_dual_middle_capital <directory> <feed SHA>
The two arms use identical prior orders, M4-A membership and weekly M2-A receipts.
The displayed box may have expired before the wick, as in the original account.
"""
from pathlib import Path
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_dual_middle as signal
from . import mac_native_traps_capital as prior
from . import observe as o
from . import peers as p

seat = prior.seat
cal = seat.mid.cal
mid = cal.mid
mac = mid.mac
lower = signal.lower
cross = lower.cross


def observe(name,weekly,batches,index,market,grid,exe):
    """Resolve the same latest strictly earlier sweep, never search backward for a passing box."""
    watches = cross.watches(name,batches,index,grid)
    links,aliases = cross.earlier.links(watches,weekly)
    rows = [r for b in batches if b["period"]==name for r in b["rows"] if r["event"] in links and "levels" in r]
    probes = {r["event"]:lower.query(r,watches[links[r["event"]]]) for r in rows}
    assert len(rows)==len(probes) and probes.keys()==links.keys()
    actual = {t["event"]:t for t in weekly["tickets"] if not t["draw"]}
    asks = {}
    for k,q in probes.items():
        t = actual[k]
        j = t["i"]-1
        assert grid[j]==q["decision"]==t["time"]-o.FIVE and q["close"]==market[t["symbol"]][0][j]
        if q["close"]>=q["bottom"]:
            asks[k] = dict(q,upper=watches[links[k]]["upper"])
    votes = mid.native.invoke(exe,list(asks.values()))
    proof,parents = {},{}
    for (k,q),yes in zip(asks.items(),votes):
        middle = (q["bottom"]+q["upper"])*.5
        assert yes==(q["close"]>=middle)
        proof[k] = dict(q,mid=middle,keep=yes)
        if yes:
            parents[k] = links[k]
    info = mac.fast.references(name,[batches],dict.fromkeys(parents,0),
                dict(tickets=list(watches.values())),weekly,parents,clocks=("15m",))
    return dict(watches=watches,aliases=aliases,links=links,proof=proof,parents=parents,reference=info)


def compare(name,opening,small,ref,base,indices,batches,exe):
    saved,_,broad,market,grid = opening(name)
    raw,_,_,_,_,times,weekly = small(name)[:7]
    assert (grid==times).all()
    unchanged = seat.joined(raw,broad,ref["added"])
    before = chain.measure(name,unchanged,market,grid)
    record = {}
    for label,index in indices.items():
        observed = observe(name,weekly,batches,index,market,grid,exe)
        parents = observed["parents"]
        if label=="single":
            assert parents==base["parents"] and observed["proof"]==base["proof"]
        joined,copies = chain.extend(unchanged,weekly,parents)
        if label=="single":
            assert copies==base["copies"]
            for key in ("tickets","alternative"):
                assert sorted(joined[key],key=chain.cap.key)==sorted(saved[key],key=chain.cap.key)
            chain.check_book(joined,ref["accounts"],market,grid)
        row = chain.evaluate(name,unchanged,weekly,before["accounts"],market,grid,parents)
        assert row["copies"]==copies
        selected = mac.pc.subset(weekly,set(parents))
        details = mac.fast.details(row,selected,observed["reference"],market,grid)
        record[label] = dict(row,details=details,**{k:v for k,v in observed.items() if k!="parents"})
    a,b = record["single"],record["dual"]
    common = a["parents"].keys()&b["parents"].keys()
    added = b["parents"].keys()-a["parents"].keys()
    dropped = a["parents"].keys()-b["parents"].keys()
    changes = {}
    for label,acc in b["accounts"].items():
        delta = chain.effect(a["accounts"][label],acc,{chain.PREFIX+k for k in added})
        changes[label] = delta
        assert abs(a["accounts"][label]["end"]-ref["accounts"][label]["end"])<1.e-8
    for k in common:
        assert a["proof"][k]["decision"]==b["proof"][k]["decision"]
        for field in ("legs","quote","paid_final","net_r"):
            assert a["details"]["all"]["rows"][k][field]==b["details"]["all"]["rows"][k][field]
    return dict(record,shared=sorted(common),added=sorted(added),dropped=sorted(dropped),
                changes=changes,without_weekly=before)


def main(root,digest):
    out = root/"okx26-mac-dual-middle-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening = prior.baseline()
    small_state,small,_ = mac.load(mid.union.ROOT,mid.union.SHA)
    control = p.archive(prior.SOURCE,prior.DIGEST)
    original = p.archive(cal.INPUT,cal.DIGEST)
    single = p.archive(lower.ROOT/"okx26-mac-first-cross.json.gz",lower.FEED)
    dual = p.archive(root/"okx26-mac-dual-middle.json.gz",digest)
    assert dual["sources"][Path(signal.__file__).name]==o.sha(Path(signal.__file__))
    assert dual["confirmation"]=="bothSides" and dual["inputs"][0]==lower.FEED
    assert all(result[k]==small_state[k]==original[k]==control[k] for k in ("versions","risk","costs"))
    indices = {k:{b["feed_sha"]:b for b in doc["batches"]} for k,doc in [("single",single),("dual",dual)]}
    batches = [b for doc,_ in signal.single.inputs() for b in doc["batches"]]
    assert indices["single"].keys()==indices["dual"].keys()=={b["feed_sha"] for b in batches}
    result["inputs"].extend([digest,*dual["inputs"],*small_state["inputs"]])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,signal.__file__,lower.__file__,
        cross.__file__,cross.earlier.__file__,mac.__file__,mac.fast.__file__,mid.__file__,mid.RULE,
        mid.native.__file__,cal.__file__,seat.__file__,chain.__file__,c.__file__])})
    with tempfile.TemporaryDirectory() as folder:
        exe = mid.build(Path(folder))
        for name in chain.WINDOWS:
            result["periods"][name] = compare(name,opening,small,control["periods"][name],
                                              original["periods"][name],indices,batches,exe)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])
