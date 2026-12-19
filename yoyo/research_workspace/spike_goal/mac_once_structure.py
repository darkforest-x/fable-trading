"""Use a live V4.2 observation for its first executable V3 confirmation only.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_once_structure <directory>
The signal has to survive its next quote. A denied slot still consumes the
opportunity. Original score and event priority break ties before allocation.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_eth_week as eth
from . import mac_goal_pace as pace
from . import mac_quality as q
from . import mac_slow_charts as slow
from . import observe as o
from . import peers as p


def chronology(items,proof):
    for t in items:
        if t["draw"]:
            continue
        k = t["event"]
        record = proof[k]
        assert record["time"]+o.FIVE==t["time"] and record["parents"]
        yield (t["time"],-t["score"],k,tuple(record["parents"]))


def first(rows):
    """Assign each parent at its first visible quote. No eventual account result is read."""
    used,decisions = {},{}
    for at,_,k,parents in sorted(rows):
        assert k not in decisions and len(set(parents))==len(parents)>0
        fresh = [v for v in parents if v not in used]
        blocked = [used[v] for v in parents if v in used]
        decisions[k] = dict(time=at,fresh=fresh,previous=blocked)
        for v in fresh:
            used[v] = k
    assert len(used)==sum(len(r["fresh"]) for r in decisions.values())
    return decisions


def main(root):
    out = root/"okx26-mac-once-structure.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening = slow.load()
    prior = p.archive(eth.INPUT,eth.DIGEST)
    assert all(prior[k]==result[k] for k in ("risk","costs","versions")) and slow.DIGEST in prior["inputs"]
    result["inputs"].append(eth.DIGEST)
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,eth.__file__,eth.live.__file__,
                          q.__file__,slow.__file__,chain.__file__,chain.omit.__file__,c.__file__])})
    for name in chain.WINDOWS:
        full,_,market,grid,_ = opening(name)
        old = prior["periods"][name]
        ids = {k for k,r in old["proof"].items() if r["parents"]}
        book = q.pc.subset(full,ids)
        chain.check_book(book,old["accounts"],market,grid)
        rows = list(chronology(book["tickets"],old["proof"]))
        audit = first(rows)
        assert audit.keys()==ids
        cut = grid[len(grid)//2]
        short = first([r for r in rows if r[0]<=cut])
        assert short=={k:v for k,v in audit.items() if v["time"]<=cut}
        keep = {k for k,v in audit.items() if v["fresh"]}
        record = q.audit(name,book,old["accounts"],market,grid,keep)
        for label,acc in record["accounts"].items():
            acc["deletion"] = chain.omit.effect(old["accounts"][label],acc,ids-keep)
            assert acc["bound"]["peak"]<=old["accounts"][label]["bound"]["peak"]+1.e-5
        result["periods"][name] = dict(record,proof=audit,clipped=len(short))
        deletion = record["accounts"]["all"]["deletion"]
        print(name,len(ids-keep),len(deletion["omitted_funded"]),round(deletion["omitted_net"],2),
              len(deletion["indirect"]),round(deletion["freed_net"],2),flush=True)
    a,b = [result["periods"][k]["proof"] for k in ("primary","recent")]
    start = pace.week_window(chain.WINDOWS["recent"][0])["expires"]
    common = {k for k in a.keys()&b.keys() if start<a[k]["time"]==b[k]["time"]}
    assert common and all(a[k]==b[k] for k in common)
    result["shared"] = len(common)
    print("shared",len(common),"ETH",b[eth.ORDER])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
