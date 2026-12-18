"""Earlier-wave additions on one 15m account, with separate hindsight diagnostics.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.waves_pooled <directory>
The allocator sees only timestamp, symbol, native priority and available equity.
No diagnostic witness is used to pick, rerank or resize a candidate.
"""
from pathlib import Path
import sys

from . import capital as c
from . import chart_attainable as oracle
from . import chart_capacity as mk
from . import chart_pooled as cp
from . import chart_warning as w
from . import chart_waves_capital as wc
from . import confirmation_capital as cc
from . import demand_ablation as d
from . import depth_capital as dc
from . import four_warning as fw
from . import observe as o
from . import opposing_cloud as fv
from . import peers as p
from . import radar_capital as cap
from . import recent_capital as uc
from . import reclaim as x
from . import reclaim_capital as rc


def source(slug):
    return p.ROOT/("exp-spike-"+slug+"-okx26-20261219-v1")/("okx26-"+slug+".json.gz")


INPUTS = dict(
    before=(source("chart-pooled"),"e53868dd461d185dfab9e0d01b6efa5c3ce4e52c37e5ffdb448abe65e7978696"),
    ideal=(source("chart-attainable"),"78093a87ade5cb704cff54e70ee56c3c6e3c9738d68fed1d54dac61a69a59b80"),
    waves=(source("chart-waves").parent/"okx26-chart-waves-capital.json.gz",
           "977e7aba21b66cfd656ecbb480649abe1ec9fe6807d0b0ed8f1968006f2e845b"))


def lists(tickets):
    duplicates = cp.representatives(tickets)
    groups = {n:[t for t in rows if t["event"] not in duplicates] for n,rows in cc.groups(tickets)}
    ids = {k:{t["event"] for t in row} for k,row in groups.items()}
    assert ids["matched"]==ids["random1"]==ids["random2"] and ids["matched"]<=ids["all"]
    assert all(len(groups[k])==len(v) for k,v in ids.items())
    return duplicates,groups


def period(name,base,fees,rolling,before,ideal,waves):
    assert not waves["replaced"]
    added = {t["event"] for t in waves["increment"]["tickets"] if not t["draw"]}
    book = wc.join(base,set(),waves["increment"])
    market,grid = (uc.marks(book,rolling) if name=="recent" else
                   dc.market_for(name,book["instruments"],fees))
    alt = {cap.key(t):t for t in book["alternative"]}
    prior,old = lists(w.eligible(base["tickets"]))
    assert prior==before["duplicates"]
    duplicates,groups = lists(book["tickets"])
    result = dict(duplicates=duplicates,accounts={},hindsight_only={})
    for label,items in groups.items():
        orig = fv.value(old[label],alt,market,grid)
        assert all(orig[k]==before["groups"][label][k] for k in orig)
        a = fv.value(items,alt,market,grid)
        a.update(source=cp.breakdown(a),attribution=fw.attribution(a,items,grid),
                 prior_end=orig["end"],impact=rc.delta(orig,a,added))
        result["accounts"][label] = a
    # Preserve all original aliases for perfect-information capacity comparisons.
    # A relocated control can have a different timestamp even for a real-time alias.
    for label,items in cc.groups(book["tickets"]):
        prior = ideal[label]
        assert len(items)-sum(t["event"] in added for t in items)==prior["candidates"]
        paths = {t["event"]:mk.fractions(t,market,grid) for t in items}
        bound = mk.compute(items,paths)
        r = oracle.verify(items,market,grid,alt,bound)
        assert all(r[k]>=prior[k]-1e-5 for k in ("peak","end"))
        r.update(prior_peak=prior["peak"],prior_end=prior["end"],relaxed=bound)
        result["hindsight_only"][label] = r
        a = result["accounts"][label]
        assert a["highest"]<=r["peak"]+1e-5 and a["end"]<=r["end"]+1e-5
        if label=="all":
            full = fv.value(items,alt,market,grid)
            assert all(a[k]==full[k] for k in ("accepted","end","highest","max_dd"))
        print(name,label,a["candidates"],a["trades"],a["win"],round(a["end"],2),round(a["max_dd"]*100,2),
              "hindsight",round(r["peak"],2),round(r["end"],2),flush=True)
    return result


def main(root):
    path = root/"okx26-waves-pooled.json.gz"
    if path.exists():
        raise FileExistsError(path)
    result,_,books,fees,rolling = d.load()
    inputs = {k:p.archive(*v) for k,v in INPUTS.items()}
    for value in inputs.values():
        assert all(result[k]==value[k] for k in ("versions","risk","costs"))
    result["inputs"].extend(v[1] for v in INPUTS.values())
    result["sources"] = {q.name:o.sha(q) for q in map(Path,[__file__,d.__file__,c.__file__,wc.__file__,
                          oracle.__file__,mk.__file__,cp.__file__,fv.__file__,fw.__file__,rc.__file__])}
    for name in x.WINDOWS:
        snapshot = {k:v["periods"][name] for k,v in inputs.items()}
        result["periods"][name] = period(name,books["15m"][name],fees,rolling,**snapshot)
    with path.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
