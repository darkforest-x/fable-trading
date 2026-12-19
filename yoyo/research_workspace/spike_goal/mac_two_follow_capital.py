"""Price the first tradable Mac H2 M3-B and measure its actual funding priority.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_two_follow_capital <directory> <feed SHA>
The two evaluation periods share a single plan. Reuse its native fills across
the overlap, keep each period's matched clocks and original chronological queue.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_add_two as add
from . import mac_fund_observer as route
from . import mac_goal_pace as pace
from . import mac_two_follow as signal
from . import mac_two_hour_capital as h2
from . import observe as o
from . import peers as p

PREFIX = "H2Cloud/"


def validate(data):
    plans = [(b["period"],r) for b in data["batches"] for r in b["rows"] if "levels" in r]
    assert len(plans)==2
    selected = dict(plans)
    assert set(selected)=={"primary","recent"} and selected["primary"]==selected["recent"]
    r = selected["primary"]
    assert r["arm"]=="V3" and r["side"]==-1 and r["model"]=="M3-B" and r["symbol"]=="PEPE-USDT-SWAP"
    assert r["follow"] and r["expanding"] and 0<r["volume"]["retest"]<1<r["volume"]["impulse"]
    assert r["levels"][0]>r["entry"]>r["levels"][1]>r["levels"][2]
    assert r["entry_time"]==r["t"]+o.FIVE<r["expires"]<chain.WINDOWS["primary"][1]
    assert r["t"]>=chain.WINDOWS["recent"][0]
    return r


def main(root,digest):
    out = root/"okx26-mac-two-follow-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    feed = p.archive(root/"okx26-mac-two-follow.json.gz",digest)
    assert feed["inputs"]==[signal.EARLY,signal.pool.SOURCE,p.INPUTS["reviews"]]
    assert {n:tuple(v) for n,v in feed["windows"].items()}==chain.WINDOWS
    row = validate(feed)
    result,start = pace.load()
    engine,_,_,_,fees,rolling = h2.load(digest)
    assert all(result[k]==engine[k] for k in ("risk","costs","versions"))
    result["inputs"].extend(engine["inputs"])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,signal.__file__,pace.__file__,
            h2.__file__,h2.h.__file__,chain.cap.__file__,chain.__file__,add.__file__,route.__file__,c.__file__])})
    result.update(engine=engine,extra={},seed=20261219)
    caches = []
    for name in chain.WINDOWS:
        if name not in ("primary","recent"):
            result["periods"][name] = dict(added=[],unchanged_from=pace.SOURCE)
            continue
        base,ref,market,grid = start(name)
        shared,rates = None,fees
        if name=="recent":
            shared,common = h2.h.rolling_reuse(result["extra"]["primary"],dict(feed,validation={"extended":[]}),rolling,fees)
            assert common=={row["event"]}
            rates = rolling["funding"]
        book,used = chain.cap.period(name,feed,rates,root,engine,arms=(),reuse=shared,windows=chain.WINDOWS,
                                     partial=True,tradables=feed["symbols"],binary_btc=True)
        caches.extend(used)
        h2.check(book,[row])
        if shared:
            assert book["reused"]==[row["event"]]
        pace.half.pool.verify_marks(book,market,grid)
        result["extra"][name] = book
        record = add.compare(name,base,ref,book,market,grid,lambda _:True,prefix=PREFIX)
        key = PREFIX+row["event"]
        assert record["added"]==[key]
        record["status"] = {label:route.disposition(a,key) for label,a in record["accounts"].items()
                            if any(r["event"]==key for r in a["accepted"]) or key in dict(a["skips"])}
        print(name,record["status"],[(t["draw"],round(t["net_r"],4)) for t in book["tickets"]],flush=True)
        result["periods"][name] = record
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for cache in caches:
        cache.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])
