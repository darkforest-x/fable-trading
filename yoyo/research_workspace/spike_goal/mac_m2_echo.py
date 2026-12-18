"""Use only the standard Mac 15m V3 evaluation after the fixed V4 observer.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_m2_echo <directory>
Return to the original M15 source before event selection. Filtering the
first-arrival output would omit later M15 observations of the same origin.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import after_mid as mid
from . import capital as c
from . import chart_leaders as lr
from . import local_four_extension as single
from . import local_m1_echo as echo
from . import observe as o
from . import peer_cloud_capital as pc
from . import peers as p
from . import reclaim as x
from . import single_m2_echo as fast
from . import week_lower as lower

INPUT = p.ROOT/"exp-spike-single-m2-echo-okx26-20261219-v1"/"okx26-single-m2-echo.json.gz"
DIGEST = "15b45c3b4581001820a9385eb8ea6200ea7639f394b23d6eda15c92e44636b99"


def weekly(source):
    events = {t["event"] for t in lr.w.eligible(source["tickets"])
              if not t["draw"] and t["event"].startswith("V3/")}
    return pc.subset(source,events)


def changes(previous,current):
    a = {chain.first.key(t):t for t in previous["tickets"] if not t["draw"]}
    out = {}
    for t in current["tickets"]:
        if t["draw"] or t["model"]!="M2-A":
            continue
        old = a[chain.first.key(t)]
        assert old["time"]<=t["time"]
        if old["time"]==t["time"]:
            assert t==old
        else:
            out[t["event"]] = dict(previous=old["event"],delay=t["time"]-old["time"])
    return out


def main(root):
    out = root/"okx26-mac-m2-echo.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening = chain.load(mid.EARLY)
    _,_,books,_,_ = single.d.load()
    feeds = lower.sources(result)
    old = p.archive(INPUT,DIGEST)
    original = p.archive(lr.WARNING,lr.DIGEST)
    feed = p.archive(*single.ll.FIXED["15m"])
    for ledger in (old,original):
        assert all(ledger[k]==result[k] for k in ("risk","costs","versions"))
    result.update(windows=x.WINDOWS)
    result["inputs"].extend([DIGEST,lr.DIGEST,single.ll.FIXED["15m"][1]])
    result["sources"].update({q.name:o.sha(q) for q in map(Path,[__file__,mid.__file__,pc.__file__,
                         echo.__file__,fast.__file__,fast.prior.__file__,single.__file__,single.ll.__file__,
                         fast.inside.__file__,lr.w.__file__])})
    for name in x.WINDOWS:
        a,b,left,_,market,grid = opening(name)
        previous = old["periods"][name]
        source = books["15m"][name]
        items,tags = single.select(feed,name,source)
        watch = pc.subset(source,tags)
        assert sorted(tags)==previous["observed"]
        assert echo.links(items,b["tickets"],arm=single.SINGLE,models=("M2-A",))==(previous["parents"],previous["aliases"])
        comparison,copies = chain.extend(a,b,previous["parents"])
        assert copies==previous["copies"]
        chain.check_book(comparison,previous["accounts"],market,grid)
        chart = weekly(source)
        ref = {k:v["V3"]["account"] for k,v in original["periods"][name].items()}
        chain.check_book(chart,ref,market,grid)
        later = changes(b,chart)
        parents,aliases = echo.links(items,chart["tickets"],arm=single.SINGLE,models=("M2-A",))
        info = fast.references(name,feeds,dict.fromkeys(parents,0),watch,chart,parents)
        record = chain.evaluate(name,a,chart,left,market,grid,parents)
        stats = fast.details(record,pc.subset(chart,set(parents)),info,market,grid)
        record.update(reference=info,observed=sorted(tags),parent_count=len(set(parents.values())),
                      aliases=aliases,details=stats,restored=later)
        for label,v in record["accounts"].items():
            v.update(fast_end=previous["accounts"][label]["end"])
        if name=="recent":
            record["eth"] = fast.prior.eth_tape(watch,chart,record,grid)
        result["periods"][name] = record
        print(name,len(later),len(later.keys()&parents.keys()),stats["all"]["signals"],flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
