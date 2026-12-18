"""Observe the archived H1 single-side V4 lower sweep before fast weekly M1.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.single_m1_echo <directory>
No V4 order is added. The source of the earlier observation is the only
change from local_m1_echo. Record the example week only after selection.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import after_mid as mid
from . import capital as c
from . import local_four_extension as single
from . import local_m1_echo as echo
from . import observe as o
from . import peer_cloud_capital as pc
from . import peers as p
from . import reclaim as x

DUAL = p.ROOT/"exp-spike-local-m1-echo-okx26-20261219-v1"/"okx26-local-m1-echo.json.gz"
REFERENCE = "2c1056cc76c8ad5ed4fda28d3fc148f34d7123a95529c5edde50161d38f68949"


def eth_tape(watch,b,record,grid):
    """Post-selection chronology of valid quotes in the NY week of Dec 14."""
    rows = []
    for book,is_weekly in ((watch,False),(b,True)):
        for t in book["tickets"]:
            if t["draw"] or t["symbol"]!="ETH-USDT-SWAP" or grid[t["end_i"]]!=x.WINDOWS["recent"][1]:
                continue
            k = t["event"]
            if is_weekly and k.split("/")[2]!="2026-12-14":
                continue
            rows.append(dict(event=k,weekly=is_weekly,model=t["model"],side=t["side"],
                             decision=t["time"]-o.FIVE,entry=t["time"],quote=t["price"],targets=t["targets"],
                             last=int(grid[t["last"]]),legs=t["legs"],parent=record["parents"].get(k)))
    return sorted(rows,key=lambda z:(z["decision"],z["event"]))


def main(root):
    out = root/"okx26-single-m1-echo.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening = chain.load(mid.EARLY)
    _,_,books,_,_ = single.d.load()
    old = p.archive(DUAL,REFERENCE)
    feed = p.archive(*single.ll.FIXED["15m"])
    paid = p.archive(single.ll.PAID,single.ll.PAID_HASH)
    for source in (old,paid):
        assert all(source[k]==result[k] for k in ("risk","costs","versions"))
    result.update(windows=x.WINDOWS)
    result["inputs"].extend([REFERENCE,single.ll.FIXED["15m"][1],single.ll.PAID_HASH])
    result["sources"].update({q.name:o.sha(q) for q in map(Path,[__file__,mid.__file__,pc.__file__,
                                echo.__file__,single.__file__,single.lp.__file__,single.ll.__file__])})
    for name in x.WINDOWS:
        a,b,left,_,market,grid = opening(name)
        dual = old["periods"][name]
        assert echo.links(a["tickets"],b["tickets"])==(dual["parents"],dual["aliases"])
        comparison,copies = chain.extend(a,b,dual["parents"])
        assert copies==dual["copies"]
        chain.check_book(comparison,dual["accounts"],market,grid)
        source = books["15m"][name]
        items,tags = single.select(feed,name,source)
        watch = pc.subset(source,tags)
        prior = paid["periods"][name]["15m"][single.SINGLE]["tagged"]
        assert chain.cc.targets(items)==prior["payments"] and items==watch["tickets"]
        chain.check_book(watch,prior["accounts"],market,grid)
        parents,aliases = echo.links(items,b["tickets"],arm=single.SINGLE)
        record = chain.evaluate(name,a,b,left,market,grid,parents)
        record.update(aliases=aliases,observed=sorted(tags),same_confirmation=sorted(parents.keys()&dual["parents"].keys()))
        echo.profile(watch,b,record,market,grid)
        for label,v in record["accounts"].items():
            v.update(dual_end=dual["accounts"][label]["end"])
        if name=="recent":
            record["eth"] = eth_tape(watch,b,record,grid)
        result["periods"][name] = record
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
