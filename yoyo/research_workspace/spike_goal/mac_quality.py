"""Compare the existing Mac S/A categories before funding on the expanded tape.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_quality <directory>
Scores are copied from native closed-bar decisions. Conditional R diagnostics
are not portfolio returns. Rebuild the exact contract union before filtering.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_union as union
from . import observe as o
from . import peer_cloud_capital as pc
from . import peers as p
from . import radar

BASE = p.ROOT/"exp-spike-mac-union-okx26-20261219-v1"/"okx26-mac-union.json.gz"
DIGEST = "c661d43481832191565b50c14457c8c4e9d15e2809017fa5c8d294099e8ec4e9"
SWIFT = o.ROOT/"yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Core/PlaybookModelV3Engine.swift"


def grade(score):
    """Locked PlaybookModelV3Engine.computeQualityScore categories at the source close."""
    assert type(score) is int and 0<=score<=100
    return "S" if score>=85 else "A" if score>=70 else "B" if score>=55 else "C"


def labels(book):
    values = {r["event"]:grade(r["score"]) for r in book["tickets"] if not r["draw"]}
    assert all(values[t["event"]]==grade(t["score"]) for t in book["tickets"])
    return values


def load():
    result,opening = union.load()
    baseline = p.archive(BASE,DIGEST)
    assert all(baseline[k]==result[k] for k in ("versions","risk","costs","inputs"))
    result["inputs"].append(DIGEST)
    result["sources"].update({q.name:o.sha(q) for q in map(Path,[__file__,union.__file__,pc.__file__])})

    def start(name):
        book,info,_,market,grid = opening(name)
        ref = baseline["periods"][name]
        assert all(ref[k]==v for k,v in info.items())
        chain.check_book(book,ref["accounts"],market,grid)
        return book,ref["accounts"],market,grid
    return result,start


def audit(name,book,ref,market,grid,keep):
    subset = pc.subset(book,keep)
    record = chain.measure(name,subset,market,grid)
    for label,acc in record["accounts"].items():
        before = ref[label]
        assert acc["highest"]<=before["bound"]["peak"]+1.e-5
        effect = chain.effect(before,acc,set())
        assert not effect["added"] and set(effect["indirect"])<=keep
        acc.update(impact=effect,prior_end=before["end"],prior_dd=before["max_dd"])
    v = record["accounts"]["all"]
    assert v["candidates"]==len(keep)
    print(name,len(keep),v["trades"],v["win"],round(v["max_dd"]*100,2),round(v["impact"]["delta"],2),
          [round(a["end"],2) for a in record["accounts"].values()],round(v["bound"]["peak"],2),flush=True)
    return record


def main(root):
    out = root/"okx26-mac-quality.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening = load()
    assert o.sha(SWIFT)==radar.ENGINES["PlaybookModelV3Engine"]
    result["sources"][SWIFT.name] = o.sha(SWIFT)
    for name in chain.WINDOWS:
        book,ref,market,grid = opening(name)
        ratings = labels(book)
        keep = {k for k,v in ratings.items() if v in ("S","A")}
        record = audit(name,book,ref,market,grid,keep)
        cells = {}
        for g in ("S","A","B","C"):
            part = pc.subset(book,{k for k,v in ratings.items() if v==g})
            groups = dict(chain.cc.groups(part["tickets"]))
            cells[g] = dict(n=len(groups["all"]),paired=chain.study.paired_sample(groups))
        assert sum(v["n"] for v in cells.values())==ref["all"]["candidates"]
        result["periods"][name] = dict(record,cells=cells,ratings=ratings)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
