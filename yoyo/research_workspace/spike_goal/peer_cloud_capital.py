"""Require more visible aligned than opposing M3 peers in the weekly V3 ledger.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.peer_cloud_capital <directory> <state SHA>
Assign membership at the source signal only. The two matched clocks inherit
that membership and never reselect themselves using their own returns.
"""
from collections import Counter
from pathlib import Path
import sys

from . import after_m1 as chain
from . import after_mid as mid
from . import capital as c
from . import observe as o
from . import peer_cloud as peers
from . import peers as p
from . import week_first as first


def state(book,feed,name):
    evidence = {}
    for t in book["tickets"]:
        if t["draw"]:
            continue
        symbol,week,_,_ = first.key(t)
        b = feed["packets"][feed["windows"][name][week]]
        assert week==b["week"]
        at = t["time"]-o.FIVE
        v = peers.decision(b,symbol,at)
        sign = (v["up"]-v["down"])*t["side"]
        evidence[t["event"]] = dict(v,decision=at,aligned=sign>0,neutral=sign==0)
    return evidence


def subset(book,events):
    return {k:[t for t in book[k] if t["event"] in events] for k in ("tickets","alternative")}


def contrast(name,book,reference,market,grid,events):
    chosen = subset(book,events)
    record = chain.measure(name,chosen,market,grid)
    for label,v in record["accounts"].items():
        original = reference[label]
        assert v["bound"]["peak"]<=original["bound"]["peak"]+1.e-5
        v.update(prior_end=original["end"],prior_dd=original["max_dd"],
                 delta=v["end"]-original["end"])
    a = record["accounts"]["all"]
    assert a["candidates"]==len(events)
    print(name,len(events),a["trades"],a["win"],round(a["max_dd"]*100,2),
          [round(v["end"],2) for v in record["accounts"].values()],round(a["bound"]["peak"],2),flush=True)
    return record


def main(root,digest):
    out = root/"okx26-peer-cloud-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    feed = p.archive(root/"okx26-peer-cloud.json.gz",digest)
    result,opening = chain.load(mid.EARLY)
    result["inputs"].append(digest)
    result["sources"].update({q.name:o.sha(q) for q in map(Path,[__file__,peers.__file__,mid.__file__])})
    for name in chain.WINDOWS:
        _,book,_,reference,market,grid = opening(name)
        data = state(book,feed,name)
        counts = Counter("agree" if z["aligned"] else "tie" if z["neutral"] else "against" for z in data.values())
        allowed = {k for k,r in data.items() if r["aligned"]}
        record = contrast(name,book,reference,market,grid,allowed)
        result["periods"][name] = dict(record,counts=dict(counts),evidence=data)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])
