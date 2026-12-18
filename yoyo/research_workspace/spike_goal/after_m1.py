"""Add first-arrival weekly V3 follow-through to the existing shared account.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.after_m1 <directory> <early-week capital SHA>
A signal in the standing account can be observed even when the account is
full. No knowledge of later orders, funding status or outcomes enters the link.
"""
from collections import Counter
from pathlib import Path
import sys

from . import capital as c
from . import chart_capacity as mk
from . import chart_pooled as cp
from . import confirmation_capital as cc
from . import demand_ablation as d
from . import depth_capital as dc
from . import early_history_capital as old
from . import early_week as early
from . import four_warning as fw
from . import local_calendar as cal
from . import local_four_omit as omit
from . import local_four_stress as ref
from . import local_lower as ll
from . import local_paired_costs as costs
from . import local_plus_four as mix
from . import observe as o
from . import opposing_cloud as fv
from . import peers as p
from . import radar_capital as cap
from . import recent_capital as uc
from . import reclaim as x
from . import reclaim_capital as rc
from . import week_confirm as study
from . import week_first as first

HIST = p.ROOT/"exp-spike-early-week-okx26-20261219-v1"
WINDOWS = {**early.history.WINDOWS,**x.WINDOWS}
FOLLOW = ("M2-A","M4-A")
PREFIX = "Weekly/"


def load(digest):
    """Reassemble only original tickets. Each group must reproduce its own funded ledger."""
    result,_,books,fees,rolling = d.load()
    _,local = ll.load_local("15m",result)
    main = p.archive(ref.INPUT,ref.DIGEST)
    direct = p.archive(first.INPUT,study.DIRECT)
    weekly = p.archive(study.BASE,study.PRIOR)
    past = p.archive(early.EARLY/"okx26-early-history-capital.json.gz",early.LEDGER)
    extra = p.archive(HIST/"okx26-early-week-capital.json.gz",digest)
    rates = p.archive(early.EARLY/"okx26-early-rates.json.gz",early.RATES)["funding"]
    for record in (main,direct,weekly,past,extra):
        assert all(record[k]==result[k] for k in ("risk","costs","versions"))
    assert early.LEDGER in extra["inputs"] and study.DIRECT in weekly["inputs"]
    result.update(windows=WINDOWS,sources={v.name:o.sha(v) for v in map(Path,[__file__,old.__file__,cap.__file__,
                        c.__file__,cc.__file__,d.__file__,mix.__file__,first.__file__,fv.__file__,mk.__file__,
                        cp.__file__,costs.__file__,rc.__file__,fw.__file__])})
    result["inputs"].extend([ref.DIGEST,study.DIRECT,study.PRIOR,early.LEDGER,early.RATES,digest])

    def opening(name):
        if name in early.history.WINDOWS:
            a,b = past["periods"][name],extra["periods"][name]
            left,right = a["accounts"],b["accounts"]
            market,grid = old.market_for(name,dict(instruments=instruments(a,b)),rates)
        else:
            source,four = local["periods"][name],books["4H"][name]
            base,fast = books["15m"][name],direct["periods"][name]
            raw,alt,aliases = mix.combine(source,four)
            drop = omit.omitted(raw)
            assert sorted(drop)==main["periods"][name]["removed"] and not aliases
            a = dict(tickets=[t for t in raw if t["event"] not in drop],
                     alternative=[t for t in alt.values() if t["event"] not in drop])
            _,b,picks,kinds = first.assemble(base,fast)
            prior = weekly["periods"][name]
            assert picks==prior["picks"] and kinds==prior["kinds"]
            left,right = main["periods"][name]["groups"],prior["accounts"]
            meta = instruments(source,four,base,fast)
            market,grid = (uc.marks(dict(instruments=meta),rolling) if name=="recent" else
                           dc.market_for(name,meta,fees))
        for book,prior in ((a,left),(b,right)):
            check_book(book,prior,market,grid)
        return a,b,left,right,market,grid
    return result,opening


def instruments(*books):
    meta = {}
    for b in books:
        for s,v in b["instruments"].items():
            prior = meta.setdefault(s,v)
            assert all(prior[k]==v[k] for k in ("start","ohlc_sha256"))
    return meta


def check_book(book,reference,market,grid):
    alt = {cap.key(t):t for t in book["alternative"]}
    for label,items in cc.groups(book["tickets"]):
        value = fv.value(items,alt,market,grid)
        assert all(reference[label][k]==v for k,v in value.items())


def links(base,weekly):
    """Pair the last quoted positive M1 with the later observation by symbol and NY expiry.

    end_i is the precommitted weekly expiry clipped to the current half-year.
    It is independent of actual exits. At equal quote times the follower is
    evaluated first, because its signal was decided five minutes earlier.
    """
    observations = [(t["time"],1,t) for t in base if not t["draw"] and
                    t["side"]==1 and t["model"].startswith("M1-")]
    signals = [(t["time"],0,t) for t in weekly if not t["draw"] and t["model"] in FOLLOW]
    latest,parents = {},{}
    for at,source,t in sorted(observations+signals,key=lambda z:(z[0],z[1],-z[2]["score"],z[2]["event"])):
        key = t["symbol"],t["end_i"]
        if source:
            if key not in latest or latest[key]["time"]<at:
                latest[key] = t
        elif key in latest:
            parent = latest[key]
            assert parent["time"]<=at-o.FIVE and t["side"]==1
            parents[t["event"]] = parent["event"]
    return parents


def extend(a,b,parents):
    """Use a distinct namespace even if the four-hour and fast signals share a chart origin."""
    standing = {cc.contract(t):t["event"] for t in a["tickets"] if not t["draw"]}
    copies = {t["event"]:standing[cc.contract(t)] for t in b["tickets"]
              if not t["draw"] and t["event"] in parents and cc.contract(t) in standing}
    added = parents.keys()-copies.keys()
    combined = {k:a[k]+[dict(t,event=PREFIX+t["event"]) for t in b[k] if t["event"] in added]
                for k in ("tickets","alternative")}
    assert not cp.representatives(combined["tickets"])
    assert len(combined["tickets"])==len(set(map(cap.key,combined["tickets"])))
    assert len(added)==sum(not t["draw"] and t["event"].startswith(PREFIX) for t in combined["tickets"])
    return combined,copies


def effect(prior,now,added):
    out = rc.delta(prior,now,added)
    a,b = [{r["event"]:r["net"] for r in v["accepted"]} for v in (prior,now)]
    lost = sum(a[k] for k in out["displaced"])
    freed = sum(b[k] for k in out["indirect"])
    resized = sum(b[k]-a[k] for k in sorted(a.keys()&b.keys()))
    assert abs(out["delta"]-out["net"]+lost-freed-resized)<1e-6
    return dict(out,lost=lost,freed=freed,resized=resized)


def measure(name,book,market,grid):
    alt = {cap.key(t):t for t in book["alternative"]}
    groups = dict(cc.groups(book["tickets"]))
    accounts = {}
    for label,items in groups.items():
        value = fv.value(items,alt,market,grid)
        paths = {t["event"]:mk.fractions(t,market,grid) for t in items}
        upper = mk.compute(items,paths)
        assert len(items)==len(paths) and value["highest"]<=upper["peak"]+1e-6 and value["end"]<=upper["end"]+1e-6
        months = (old.monthly(name,value,items,market,grid) if name in early.history.WINDOWS else
                  cal.split(name,items,market,grid,value)["monthly"])
        accounts[label] = dict(value,bound=upper,monthly=months,attribution=fw.attribution(value,items,grid))
    return dict(accounts=accounts,paired=study.paired_sample(groups))


def evaluate(name,a,b,left,market,grid,parents):
    book,copies = extend(a,b,parents)
    result = measure(name,book,market,grid)
    added = {PREFIX+k for k in parents.keys()-copies.keys()}
    actual = {t["event"]:t for t in b["tickets"] if not t["draw"]}
    for label,value in result["accounts"].items():
        prior = left[label]
        value.update(prior_end=prior["end"],prior_dd=prior["max_dd"],impact=effect(prior,value,added))
    value = result["accounts"]["all"]
    result.update(parents=parents,copies=copies,counts=dict(Counter(actual[k]["model"] for k in parents)))
    print(name,result["counts"],len(copies),value["impact"]["added"],round(value["impact"]["net"],2),
          round(value["impact"]["delta"],2),round(100*value["max_dd"],2),
          [round(v["end"],2) for v in result["accounts"].values()],round(value["bound"]["peak"],2),flush=True)
    return result


def main(root,digest):
    out = root/"okx26-after-m1.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening = load(digest)
    for name in WINDOWS:
        a,b,left,_,market,grid = opening(name)
        parents = links(a["tickets"],b["tickets"])
        result["periods"][name] = evaluate(name,a,b,left,market,grid,parents)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])
