"""Isolate peer-aligned M4-A from the mixed weekly V3 book.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.cloud_m4 <directory>
Selection reads only the weekly model label and the prior point-in-time peer
vote. Funded identities are inspected only after both accounts are complete.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import after_mid as mid
from . import capital as c
from . import observe as o
from . import peer_cloud_capital as pc
from . import peers as p

BASE = p.ROOT/"exp-spike-peer-cloud-okx26-20261219-v1"
VOTES = "61d3cad0f4e333ef0fb7749dd1127186d786926f1cfda677f0342c596295e2f8"
ACCOUNTS = "2ebe348b793c120eb2a8f7a057587ea88fdfcada7a947340804a5b4983db14fb"


def changed(old,new):
    before = {r["event"]:r["net"] for r in old["accepted"] if r["model"]=="M4-A"}
    after = {r["event"]:r["net"] for r in new["accepted"]}
    assert all(r["model"]=="M4-A" for r in new["accepted"])
    extra = sorted(after.keys()-before.keys())
    missing = sorted(before.keys()-after.keys())
    retained = sorted(before.keys()&after.keys())
    source = sum(before.values())
    added = sum(after[k] for k in extra)
    lost = sum(before[k] for k in missing)
    resized = sum(after[k]-before[k] for k in retained)
    assert abs(c.CAPITAL+source+added-lost+resized-new["end"])<1e-6
    return dict(prior_n=len(before),prior_net=source,released=extra,released_net=added,
                lost=missing,lost_net=lost,resized=resized,retained=len(retained))


def select(book,evidence):
    return {t["event"] for t in book["tickets"] if not t["draw"] and t["model"]=="M4-A"
            and evidence[t["event"]]["aligned"]}


def load():
    feed = p.archive(BASE/"okx26-peer-cloud.json.gz",VOTES)
    peer = p.archive(BASE/"okx26-peer-cloud-capital.json.gz",ACCOUNTS)
    result,opening = chain.load(mid.EARLY)
    assert VOTES in peer["inputs"] and all(peer[k]==result[k] for k in ("risk","costs","versions"))
    result["inputs"].extend([VOTES,ACCOUNTS])
    result["sources"].update({q.name:o.sha(q) for q in map(Path,[__file__,pc.__file__,pc.peers.__file__,mid.__file__])})

    def rebuild(name):
        a,b,left,right,market,grid = opening(name)
        prior = peer["periods"][name]
        data = pc.state(b,feed,name)
        assert data==prior["evidence"]
        full = pc.subset(b,{k for k,v in data.items() if v["aligned"]})
        chain.check_book(full,prior["accounts"],market,grid)
        return a,b,left,right,market,grid,data,prior["accounts"]
    return result,rebuild


def main(root):
    out = root/"okx26-cloud-m4.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening = load()
    for name in chain.WINDOWS:
        _,b,_,_,market,grid,data,prior = opening(name)
        chosen = select(b,data)
        record = pc.contrast(name,b,prior,market,grid,chosen)
        for label,account in record["accounts"].items():
            account["migration"] = changed(prior[label],account)
        result["periods"][name] = dict(record,chosen=sorted(chosen))
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
