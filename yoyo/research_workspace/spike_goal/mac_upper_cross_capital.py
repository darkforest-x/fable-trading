"""Add only a strictly later weekly M1-D after an observed upper extension.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_upper_cross_capital <directory> <feed SHA>
Retain original M15 long reclaim events. The short confirmation is native;
no preselected price, later pivot, funding result or future outcome is queried.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import early_mac_capital as mac
from . import mac_add_two as add
from . import mac_first_cross_capital as cross
from . import mac_fund_observer as route
from . import mac_reclaim_weeks as base
from . import mac_union as union
from . import mac_upper_cross as signal
from . import observe as o
from . import peers as p

PREFIX = "Upper15/"


def lookup(row,observations):
    """Latest strictly prior upper wick on the same symbol and NY source week."""
    assert row["model"]=="M1-D" and row["side"]==-1 and row["arm"]=="V3"
    assert row["entry_time"]==row["t"]+o.FIVE and row["t"]%o.QUARTER==0
    prior = [w for w in observations if w["symbol"]==row["symbol"] and w["week"]==row["week"] and w["t"]<row["t"]]
    if not prior:
        return None
    w = max(prior,key=lambda z:z["t"])
    assert w["ready"]<=w["t"]-o.QUARTER and w["t"]%o.QUARTER==0
    assert w["previous"]<=w["line"]<w["high"]
    return w["event"]


def evaluate(name,inputs,batches,index,ref):
    raw,_,_,_,market,grid,weekly,source = inputs[:8]
    original,copies = chain.extend(raw,weekly,ref["parents"])
    assert copies==ref["copies"]
    chain.check_book(original,ref["accounts"],market,grid)
    parents = cross.watches(name,batches,index,grid)
    watches = {k:{u:v for u,v in w.items() if u!="targets"} for k,w in parents.items()}
    rows = [r for b in batches if b["period"]==name for r in b["rows"]
            if r["arm"]=="V3" and r["model"]=="M1-D" and "levels" in r]
    actual = {t["event"]:t for t in source["tickets"] if not t["draw"] and t["model"]=="M1-D"
              and t["event"].startswith("V3/")}
    assert len(rows)==len(actual) and {r["event"] for r in rows}==actual.keys()
    links = {}
    for r in rows:
        k = r["event"]
        parent = lookup(r,watches.values())
        t = actual[k]
        assert r["t"]==grid[t["i"]-1] and r["entry_time"]==t["time"] and r["entry"]==t["price"]
        assert r["side"]==t["side"] and r["symbol"]==t["symbol"] and r["score"]==t["score"]
        assert market[t["symbol"]][0][t["i"]-1]==r["close"]
        if parent:
            assert watches[parent]["end_i"]==t["end_i"]
            links[k] = parent
    extra = dict(route.pc.subset(source,set(links)),accounts={})
    result = add.compare(name,original,ref["accounts"],extra,market,grid,lambda _:True,prefix=PREFIX)
    ids = {k[len(PREFIX):] for k in result["added"]}
    tickets = route.pc.subset(extra,ids)["tickets"]
    pairs = chain.study.paired_sample(dict(chain.cc.groups(tickets)))
    result.update(links=links,observed=watches,offered=len(rows),incremental_paired=pairs)
    a = result["accounts"]["all"]
    added = set(result["added"])
    funded = [v for v in a["accepted"] if v["event"] in added]
    assert len(funded)==a["impact"]["added"]
    result["wins"] = sum(r["net"]>0 for r in funded)
    print(name,len(watches),len(rows),len(links),len(funded),result["wins"],
          round(a["impact"]["net"],2),round(a["impact"]["delta"],2),flush=True)
    return result


def main(root,digest):
    out = root/"okx26-mac-upper-cross-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    data = p.archive(root/"okx26-mac-upper-cross.json.gz",digest)
    prior = p.archive(base.ROOT/"okx26-mac-cross-reclaim.json.gz",base.LEDGER)
    assert data["inputs"][0]==signal.lower.FEED and data["native"]["engines"]==signal.low.radar.ENGINES
    assert {k:tuple(v) for k,v in data["windows"].items()}==chain.WINDOWS and data["windows"]==prior["windows"]
    index = {b["feed_sha"]:b for b in data["batches"]}
    batches = [b for doc,_ in signal.low.inputs() for b in doc["batches"]]
    assert len(index)==len(data["batches"]) and index.keys()=={b["feed_sha"] for b in batches}
    result,start,_ = mac.load(union.ROOT,union.SHA)
    assert all(result[k]==prior[k] for k in ("risk","costs","versions"))
    result.update(windows=chain.WINDOWS)
    result["inputs"].extend([digest,base.LEDGER,*data["inputs"]])
    result["sources"].update({q.name:o.sha(q) for q in map(Path,[__file__,signal.__file__,base.__file__,
                        mac.__file__,add.__file__,chain.__file__,cross.__file__,union.__file__,
                        chain.fv.__file__,route.__file__,c.__file__])})
    for name in chain.WINDOWS:
        result["periods"][name] = evaluate(name,start(name),batches,index,prior["periods"][name])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])
