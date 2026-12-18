"""Omit one NY source week of M15 reclaim supplements, leaving standing orders intact.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_reclaim_weeks <directory>
Rebuild admissions for every source week, including those with zero actual
funding. Random clocks inherit the source event's omitted week.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import early_mac_capital as mac
from . import mac_cross_reclaim as base
from . import mac_union as union
from . import observe as o
from . import peers as p

ROOT = p.ROOT/"exp-spike-mac-cross-reclaim-okx26-20261219-v1"
LEDGER = "c074b39a50b1bd2c1fc0483c094a62484406fc76fd2fd3cfebbe18f60d5da334"


def omissions(parents):
    """Group only the incremental event keys by native source week, before reading results."""
    weeks = {}
    for event in parents:
        arm,symbol,week,model,_ = event.split("/")
        assert arm=="V3" and model=="M2-A" and symbol.endswith("-USDT-SWAP")
        weeks.setdefault(week,set()).add(event)
    assert sum(map(len,weeks.values()))==len(parents)
    return {w:sorted(rows) for w,rows in sorted(weeks.items())}


def changes(before,after,removed):
    """Decompose full minus omitted into cash from removed, displaced and resized entries."""
    a,b = ({v["event"]:v["net"] for v in doc["accepted"]} for doc in (before,after))
    assert not removed&b.keys()
    direct = sum(a[k] for k in sorted(removed&a.keys()))
    freed = sum(b[k] for k in sorted(b.keys()-a.keys()))
    indirect = sum(a[k] for k in sorted(a.keys()-b.keys()-removed))
    resized = sum(a[k]-b[k] for k in sorted(a.keys()&b.keys()))
    delta = before["end"]-after["end"]
    assert abs(delta-direct+freed-indirect-resized)<1.e-6
    return dict(funded=len(removed&a.keys()),direct=direct,freed=freed,indirect=indirect,
                resized=resized,effect=delta,**{k:after[k] for k in ("candidates","trades","win","end",
                                             "max_dd","highest","components","stress")})


def evaluate(inputs,ref):
    raw,_,standing,_,market,grid,weekly = inputs[:7]
    parents = ref["parents"]
    full,copies = chain.extend(raw,weekly,parents)
    assert copies==ref["copies"]
    chain.check_book(raw,standing,market,grid)
    chain.check_book(full,ref["accounts"],market,grid)
    rows = {}
    for week,events in omissions(parents).items():
        subset = {k:v for k,v in parents.items() if k not in events}
        removed = {chain.PREFIX+k for k in events if k not in copies}
        book,aliases = chain.extend(raw,weekly,subset)
        assert aliases=={k:v for k,v in copies.items() if k in subset}
        for field in ("tickets","alternative"):
            assert [t for t in full[field] if t["event"] not in removed]==book[field]
        alt = {chain.cap.key(t):t for t in book["alternative"]}
        cells = {}
        for label,items in chain.cc.groups(book["tickets"]):
            after = chain.fv.value(items,alt,market,grid)
            before = ref["accounts"][label]
            cells[label] = changes(before,after,removed)
            cells[label]["vs_standing"] = after["end"]-standing[label]["end"]
        rows[week] = dict(accounts=cells,events=events)
    summary = {}
    for label,before in ref["accounts"].items():
        cases = [r["accounts"][label] for r in rows.values()]
        assert before["prior_end"]==standing[label]["end"]
        assert sum(r["funded"] for r in cases)==before["impact"]["added"]
        assert abs(sum(r["direct"] for r in cases)-before["impact"]["net"])<1.e-6
        summary[label] = dict(full=before["end"],standing=before["prior_end"],count=len(cases),
                    funded_weeks=sum(r["funded"]>0 for r in cases),
                    above=sum(r["vs_standing"]>1.e-6 for r in cases),
                    low=min(r["end"] for r in cases),high=max(r["end"] for r in cases))
    return dict(weeks=rows,summary=summary)


def main(root):
    out = root/"okx26-mac-reclaim-weeks.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,_ = mac.load(union.ROOT,union.SHA)
    prior = p.archive(ROOT/"okx26-mac-cross-reclaim.json.gz",LEDGER)
    assert all(prior[k]==result[k] for k in ("versions","risk","costs"))
    assert {k:tuple(v) for k,v in prior["windows"].items()}==chain.WINDOWS
    assert prior["inputs"][:len(result["inputs"])]==result["inputs"] and base.LEDGER in prior["inputs"]
    result.update(windows=chain.WINDOWS,inputs=prior["inputs"]+[LEDGER],diagnostic_only=True)
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,base.__file__,mac.__file__,
                              chain.__file__,chain.fv.__file__,chain.cc.__file__,c.__file__])})
    for name in chain.WINDOWS:
        entry = evaluate(start(name),prior["periods"][name])
        result["periods"][name] = entry
        print(name,entry["summary"]["all"],flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
