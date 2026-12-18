"""Value only new M4-A contracts in Nautilus, restoring unchanged control cohorts.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.four_demand_capital <directory>
The combined pool is a mathematical ceiling, never a traded strategy. All
accounts skip M2-D warnings. Original and follow-up draw sets stay separate.
"""
from pathlib import Path
import platform
import sys

import numpy as np
import pandas as pd

from . import capital as c
from . import chart_btc_capital as bc
from . import chart_capacity as mk
from . import chart_quarter as chart
from . import chart_warning as w
from . import confirmation_capital as cc
from . import depth_capital as dc
from . import four_concentration as co
from . import four_hour_capital as h
from . import four_range as fr
from . import four_retest_capital as fc
from . import four_warning as fw
from . import monday_reclaim_capital as mc
from . import observe as o
from . import opposing_cloud as fv
from . import peers as p
from . import radar_capital as cap
from . import recent_capital as uc
from . import reclaim as x
from . import reclaim_capital as rc

FEED = "d12f82d45087d0858a4e82143b0ec1748665ea39a7dee7549f0d094e94a3f655"


def subset(feed):
    def keep(r):
        if r["model"]!="M4-A" or "levels" not in r:
            return False
        assert r["trigger"]==r["msb"]<r["watch"]["touch"]<=r["watch"]["at"]==r["t"]
        assert r["watch"]["status"]=="review" and r["entry_time"]==r["t"]+o.FIVE<r["expires"]
        assert r["levels"]==[r["stop"],r["target"],r["target"]]
        return True
    return dict(feed,batches=[dict(b,rows=[r for r in b["rows"] if keep(r)]) for b in feed["batches"]])


def replace(old,new):
    base = dict(old)
    for key in ("tickets","alternative"):
        assert all(t["model"]=="M4-A" for t in new[key])
        base[key] = [t for t in old[key] if t["model"]!="M4-A"]
    return mc.joined(base,new)


def check(name,old,new,reference,fees,rolling):
    book = replace(old,new)
    market,grid = (uc.marks(book,rolling) if name=="recent" else
                   dc.market_for(name,book["instruments"],fees))
    alt = {cap.key(t):t for t in book["alternative"]}
    prior_alt = {cap.key(t):t for t in old["alternative"]}
    orig = dict(cc.groups(w.eligible(old["tickets"])))
    result = {}
    for label,items in cc.groups(w.eligible(book["tickets"])):
        if label=="matched":
            paired = {t["event"] for t in items}
        if label.startswith("random"):
            assert paired=={t["event"] for t in items}
        paths = {t["event"]:mk.fractions(t,market,grid) for t in items}
        assert len(paths)==len(items)
        union = mk.compute(items,paths)
        if label=="all":
            union.update(mk.weeks(items,paths,grid,union))
        records = dict(union=union)
        for arm in chart.ARMS:
            previous = [t for t in orig[label] if t["event"].startswith(arm+"/")]
            current = [t for t in items if t["event"].startswith(arm+"/")]
            original = fv.value(previous,prior_alt,market,grid)
            assert all(reference[arm][label][k]==v for k,v in original.items())
            now = fv.value(current,alt,market,grid)
            bound = mk.compute(current,paths)
            assert now["highest"]<=bound["peak"]<=union["peak"]+1e-5
            assert now["end"]<=bound["end"]<=union["end"]+1e-5
            changed = {t["event"] for t in current if t["model"]=="M4-A"}
            first = [t for t in original["accepted"] if t["model"]=="M4-A"]
            records[arm] = dict(now,prior_end=original["end"],prior_dd=original["max_dd"],
                                prior_trades=original["trades"],prior_m4=len(first),
                                prior_m4_net=sum(t["net"] for t in first),bound=bound,
                                attribution=fw.attribution(now,current,grid),impact=rc.delta(original,now,changed))
        result[label] = records
    for arm in chart.ARMS:
        r = result["all"][arm]
        print(name,arm,round(r["prior_end"],2),[round(v[arm]["end"],2) for v in result.values()],
              round(r["max_dd"]*100,2),r["impact"]["added"],round(r["impact"]["net"],2),flush=True)
    print(name,"union ceiling",union_summary(result),flush=True)
    return result


def union_summary(result):
    return [round(r["union"]["peak"],2) for r in result.values()]


def run(root,feed,inputs,ledgers,previous,reference,producer):
    import nautilus_trader
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    btc = p.archive(mk.BASE/"okx26-chart-btc.json.gz",bc.FEED)
    _,_,rolling,_,_,fees = rc.load()
    bc.attach(btc,fees,rolling)
    versions = [platform.python_version(),np.__version__,pd.__version__,nautilus_trader.__version__]
    sources = {q.name:o.sha(q) for q in map(Path,[__file__,producer,nt.__file__,c.__file__,cap.__file__,
               uc.__file__,rc.__file__,cc.__file__,mk.__file__,fv.__file__,h.__file__,fw.__file__,w.__file__])}
    engine = dict(sources=sources,versions=versions,
                  inputs=inputs+[bc.FEED,uc.FEED,rc.EXTRA,c.FILES["funding"],rc.e.FUNDING_HASH])
    for ledger in ledgers:
        assert ledger["engine"]["versions"]==versions
        assert ledger["engine"]["sources"]["nautilus_independent.py"]==o.sha(Path(nt.__file__))
        assert ledger["risk"]==[c.CAPITAL,c.SLOTS,c.RISK,c.CAP] and ledger["costs"]==[c.MAKER,c.TAKER,c.SLIP]
    assert {k:tuple(v) for k,v in feed["windows"].items()}==x.WINDOWS
    result = dict(engine=engine,risk=ledger["risk"],costs=ledger["costs"],periods={},seed=20261219)
    data,caches = subset(feed),[]
    for name in x.WINDOWS:
        old = previous[name]
        shared,common,rates = None,set(),fees
        if name=="recent":
            rates = rolling["funding"]
            shared,common = h.rolling_reuse(result["periods"]["primary"]["increment"],data,rolling,fees)
        new,used = cap.period(name,data,rates,root,engine,arms=(),reuse=rc.actuals(old,shared),
                              windows=x.WINDOWS,partial=True,tradables=data["symbols"])
        caches.extend(used)
        assert common<=set(new["reused"])
        summary = check(name,old,new,reference[name],fees,rolling)
        result["periods"][name] = dict(increment=new,groups=summary)
    return result,caches


def save(out,result,caches):
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for cache in caches:
        cache.unlink()


def main(root):
    out = root/"okx26-four-demand-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    feed = p.archive(root/"okx26-four-demand.json.gz",FEED)
    assert feed["input"]==fc.FEED
    old = p.archive(fr.BASE/"okx26-four-retest-capital.json.gz",fr.LEDGER)
    prior = p.archive(co.WARNING,co.DIGEST)
    reference = {n:prior["periods"][n]["retest"] for n in x.WINDOWS}
    save(out,*run(root,feed,[FEED,fr.LEDGER,co.DIGEST],[old],old["periods"],reference,__file__))


if __name__=="__main__":
    main(Path(sys.argv[1]))
