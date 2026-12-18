"""Move the unchanged Mac 15m M2-A confirmation test two halves earlier.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.early_mac_capital <directory> <receipt SHA>
The structural observer is never routed as a cash order. New matched dates
are generated on the earlier clock, so compare actual terms rather than the
number of available control dates when verifying same-time signals.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import after_mid as mid
from . import capital as c
from . import early_mac as data
from . import early_single_capital as old
from . import mac_m2_echo as mac
from . import observe as o
from . import peer_cloud_capital as pc
from . import peers as p
from . import single_m2_echo as fast
from . import week_lower as lower

PRIOR = p.ROOT/"exp-spike-mac-m2-echo-okx26-20261219-v1"/"okx26-mac-m2-echo.json.gz"
MAC = "c76e3d30819ec891dcc9e48c6aab2dfe0070cb33d47496582bccb64a61fc350c"


def compare(previous,current):
    first = {chain.first.key(t):t for t in previous["tickets"] if not t["draw"]}
    restored = {}
    for t in current["tickets"]:
        if t["draw"] or t["model"]!="M2-A":
            continue
        before = first[chain.first.key(t)]
        assert before["time"]<=t["time"]
        if before["time"]==t["time"]:
            assert all(before[k]==t[k] for k in ("event","score","last","net_r"))
            assert chain.cc.contract(before)==chain.cc.contract(t)
        else:
            restored[t["event"]] = dict(previous=before["event"],delay=t["time"]-before["time"])
    return restored


def load(root,digest):
    result,opening = chain.load(mid.EARLY)
    new = p.archive(root/"okx26-early-mac.json.gz",digest)
    before = p.archive(data.FOLDER/"okx26-early-single-capital.json.gz",data.BEFORE)
    later = p.archive(PRIOR,MAC)
    _,_,books,_,_ = fast.single.d.load()
    prior = p.archive(*data.s.ll.FIXED["15m"])
    feed = p.archive(data.FOLDER/"okx26-early-single.json.gz",data.FEED)
    history = p.archive(data.s.WEEK,data.s.SHA)
    weekly = p.archive(chain.HIST/"okx26-early-week-capital.json.gz",mid.EARLY)
    for record in (new,before,later,weekly):
        assert all(result[k]==record[k] for k in ("risk","costs","versions"))
    assert data.FEED in new["inputs"] and data.FEED in before["inputs"]
    result["inputs"].extend([digest,data.BEFORE,data.FEED,data.s.SHA,MAC,data.s.ll.FIXED["15m"][1]])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,old.__file__,data.__file__,mac.__file__,
                    mid.__file__,fast.echo.__file__,fast.inside.__file__,fast.__file__,pc.__file__,mac.lr.w.__file__])})
    latest = lower.sources(result)
    past = [[dict(b,rows=b[key]) for b in history["batches"]] for key in data.s.e.CLOCKS]
    rates = p.archive(data.s.e.EARLY/"okx26-early-rates.json.gz",data.s.e.RATES)["funding"]

    def build(name):
        a,b,left,right,market,grid = opening(name)
        early = name in before["periods"]
        source = new["periods"][name] if early else books["15m"][name]
        if early:
            market,other = chain.old.market_for(name,dict(instruments=chain.instruments(a,b,source)),rates)
            assert (other==grid).all()
        chart = mac.weekly(source)
        watch,_ = old.watch(feed if early else prior,name,grid)
        ref = before["periods"][name] if early else later["periods"][name]
        picks = weekly["periods"][name]["picks"] if early else dict.fromkeys(ref["parents"],0)
        check = old.reconcile(name,ref,a,b if early else chart,watch,market,grid,
                              past if early else latest,picks)
        return a,b,left,right,market,grid,chart,source,watch,ref,check
    return result,build,past


def main(root,digest):
    out = root/"okx26-early-mac-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening,feeds = load(root,digest)
    result.update(windows=data.s.e.history.WINDOWS,verified={})
    for name in fast.x.WINDOWS:
        result["verified"][name] = opening(name)[-1]
    print("Mac parity",result["verified"],flush=True)
    for name in result["windows"]:
        a,b,left,_,market,grid,chart,_,watch,ref,check = opening(name)
        later = compare(b,chart)
        parents,aliases = old.cohort(watch,chart)
        info = fast.references(name,feeds,dict.fromkeys(parents,0),watch,chart,parents)
        record = chain.evaluate(name,a,chart,left,market,grid,parents)
        stats = fast.details(record,pc.subset(chart,set(parents)),info,market,grid)
        record.update(reference=info,observed=ref["observed"],parent_count=len(set(parents.values())),
                      aliases=aliases,details=stats,restored=later,verified=check)
        for label,v in record["accounts"].items():
            v["fast_end"] = ref["accounts"][label]["end"]
        print(name,len(later),len(later.keys()&parents.keys()),stats["all"]["signals"],flush=True)
        result["periods"][name] = record
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])
