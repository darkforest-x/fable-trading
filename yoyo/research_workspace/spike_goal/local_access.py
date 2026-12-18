"""Separate perfect hindsight on already funded identities from all opportunities.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.local_access <directory>
Both optimizations know the future. No new entries backfill a dropped admission
in the restricted set. The unrestricted comparator may choose previously skipped
orders. Both use identical signed marks and replay their witnesses.
"""
from collections import Counter
from pathlib import Path
import sys

from . import after_m1 as chain
from . import after_mid as mid
from . import capital as c
from . import chart_attainable as oracle
from . import local_weekly as union
from . import observe as o
from . import peers as p

INPUT = p.ROOT/"exp-spike-local-weekly-okx26-20261219-v1"/"okx26-local-weekly.json.gz"
DIGEST = "c98c11554e5fb23f7ee197c427dcfd3685a6482539a2b10f6e4ec0f316c37496"


def overlap(actual,optimal):
    reasons = dict(actual["skips"])
    known = {r["event"] for r in actual["accepted"]}
    assert not known.intersection(reasons)
    chosen = [r["event"] for r in optimal["accepted"]]
    counts = Counter("held" if k in known else reasons[k] for k in chosen)
    assert sum(counts.values())==len(set(chosen))==optimal["trades"]
    return dict(counts)


def load():
    previous = p.archive(INPUT,DIGEST)
    result,opening = chain.load(mid.EARLY)
    assert all(previous[k]==result[k] for k in ("costs","versions","risk"))
    result["inputs"].append(DIGEST)
    result["sources"].update({q.name:o.sha(q) for q in map(Path,[__file__,union.__file__,mid.__file__,oracle.__file__])})

    def rebuild(name):
        a,b,left,_,market,grid = opening(name)
        prior = previous["periods"][name]
        parents,aliases = union.plan(b)
        assert aliases==prior["weekly_aliases"] and parents==prior["parents"]
        book,copies = chain.extend(a,b,parents)
        assert copies==prior["copies"]
        union.checks(a,b,aliases,prior)
        chain.check_book(book,prior["accounts"],market,grid)
        return book,prior["accounts"],market,grid
    return result,rebuild


def diagnose(items,market,grid,alt,old):
    accepted = {r["event"] for r in old["accepted"]}
    subset = [t for t in items if t["event"] in accepted]
    assert len(subset)==old["trades"]
    check = c.allocate(subset,market,grid)
    assert all(check[k]==old[k] for k in ("end","accepted","components","max_dd"))
    full = oracle.verify(items,market,grid,alt,old["bound"])
    held = oracle.verify(subset,market,grid,alt,old["bound"])
    for k,actual in (("end","end"),("peak","highest")):
        assert old[actual]<=held[k]+1.e-5 and held[k]<=full[k]+1.e-5
    return dict(funded=held,all=full,causal_end=old["end"],causal_dd=old["max_dd"],
                overlap={field:overlap(old,full[field]) for field in ("witness","terminal_witness")})


def main(root):
    out = root/"okx26-local-access.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening = load()
    result["hindsight_only"] = True
    for name in chain.WINDOWS:
        book,prior,market,grid = opening(name)
        alt = {chain.cap.key(t):t for t in book["alternative"]}
        records = {}
        for label,items in chain.cc.groups(book["tickets"]):
            row = diagnose(items,market,grid,alt,prior[label])
            records[label] = row
            print(name,label,round(row["funded"]["peak"],2),round(row["all"]["peak"],2),
                  row["overlap"]["witness"],flush=True)
        result["periods"][name] = records
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
