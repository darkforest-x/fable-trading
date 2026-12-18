"""Add the unchanged weekly M4-A peer cohort to the standing shared book.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.local_cloud_m4 <directory>
Expiry attribution is calculated after funding and does not affect selection.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import cloud_m4 as m
from . import observe as o
from . import peer_cloud_capital as pc
from . import peers as p

M4 = p.ROOT/"exp-spike-cloud-m4-okx26-20261219-v1"/"okx26-cloud-m4.json.gz"
DIGEST = "2d1eae0c061f664505f2a8b9d38ee48de929e85ec6a311076b992b711dc31bc0"


def load():
    solo = p.archive(M4,DIGEST)
    result,opening = m.load()
    assert m.ACCOUNTS in solo["inputs"]
    result["inputs"].append(DIGEST)
    result["sources"][Path(__file__).name] = o.sha(Path(__file__))

    def rebuild(name):
        a,b,left,right,market,grid,data,_ = opening(name)
        chosen = m.select(b,data)
        prior = solo["periods"][name]
        assert sorted(chosen)==prior["chosen"]
        chain.check_book(pc.subset(b,chosen),prior["accounts"],market,grid)
        return a,b,left,right,market,grid,{k:data[k]["decision"] for k in sorted(chosen)},prior
    return result,rebuild


def by_expiry(before,after,delta):
    changes = {k:after.get(k,0)-before.get(k,0) for k in sorted(before.keys()|after.keys())}
    assert abs(sum(changes.values())-delta)<1.e-6
    return changes


def attribution(a,b,parents,left,record,grid):
    chosen = pc.subset(b,set(parents))
    grouped = dict(chain.cc.groups(chosen["tickets"]))
    for label,items in chain.cc.groups(a["tickets"]):
        account = record["accounts"][label]
        prior = chain.fw.attribution(left[label],items,grid)
        change = by_expiry(prior["expiry"],account["attribution"]["expiry"],account["impact"]["delta"])
        funded = {r["event"]:r for r in account["accepted"]}
        added = []
        for t in grouped[label]:
            event = chain.PREFIX+t["event"]
            if event in funded:
                added.append(dict(event=event,symbol=t["symbol"],entry=t["time"],
                                  expiry=int(grid[t["end_i"]]),net=funded[event]["net"]))
        assert len(added)==account["impact"]["added"]
        assert abs(sum(r["net"] for r in added)-account["impact"]["net"])<1.e-6
        account.update(expiry_delta=change,admitted=added)


def main(root):
    out = root/"okx26-local-cloud-m4.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening = load()
    for name in chain.WINDOWS:
        a,b,left,_,market,grid,parents,_ = opening(name)
        record = chain.evaluate(name,a,b,left,market,grid,parents)
        attribution(a,b,parents,left,record,grid)
        result["periods"][name] = record
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
