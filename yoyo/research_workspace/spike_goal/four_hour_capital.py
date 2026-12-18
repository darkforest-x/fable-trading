"""Value an independent four-hour chart ledger with the standing native protocol.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.four_hour_capital <directory>
Fixed 5m executed quote and mark clocks. Reuse receipts only for identical
economic terms. The source chart is not used to rank the new orders.
"""
from collections import Counter, defaultdict
from pathlib import Path
import platform
import sys

import numpy as np
import pandas as pd

from . import capital as c
from . import chart_btc_capital as bc
from . import chart_capacity as mk
from . import chart_cloud as cf
from . import chart_monday_capital as cm
from . import chart_quarter as chart
from . import confirmation_capital as cc
from . import depth_capital as dc
from . import monday_reclaim_capital as mc
from . import observe as o
from . import opposing_cloud as fv
from . import peers as p
from . import radar_capital as cap
from . import recent as u
from . import recent_capital as uc
from . import reclaim as x
from . import reclaim_capital as rc

FEED = "c60242fc26df49b7df71e2d5b65c9faeca71374fa66d0aec41f499d045756438"


def inspect(name,book,fees,rolling,reference):
    market,grid = (uc.marks(book,rolling) if name=="recent" else
                   dc.market_for(name,book["instruments"],fees))
    other = {cap.key(t):t for t in book["alternative"]}
    limits = {}
    for label,group in cc.groups(book["tickets"]):
        paths = {t["event"]:mk.fractions(t,market,grid) for t in group}
        assert len(paths)==len(group)
        estimates = {"union":mk.compute(group,paths)}
        for arm in chart.ARMS:
            items = [t for t in group if t["event"].startswith(arm+"/")]
            actual = fv.value(items,other,market,grid)
            old = book["accounts"][arm][label]
            assert all(actual[k]==v for k,v in old.items() if k in actual)
            prior = reference[arm][label]
            old.update(highest=actual["highest"],highest_time=actual["highest_time"],
                       prior={k:prior[k] for k in ("candidates","trades","end","max_dd","highest")},
                       models=dict(Counter(t["model"] for t in actual["accepted"])))
            estimates[arm] = mk.compute(items,paths)
            assert actual["highest"]<=estimates[arm]["peak"]<=estimates["union"]["peak"]+1e-5
            assert actual["end"]<=estimates[arm]["end"]<=estimates["union"]["end"]+1e-5
        limits[label] = estimates
    book["limits"] = limits
    print(name,"all peaks",[(k,round(v["peak"],2)) for k,v in limits["all"].items()],flush=True)


def rolling_reuse(earlier,feed,rolling,fees):
    events = [r for z in feed["batches"] if z["period"]=="recent" for r in z["rows"] if "levels" in r]
    first,common = cm.portable(earlier,events,set(feed["validation"]["extended"]))
    return uc.reuse_shared(earlier,rolling,first,common,rates=fees),set(first)


def same_cohort(previous,fallback):
    """Preserve identical parents with their original timing draws, including alternative paths."""
    parents = {t["event"]:t for t in previous["tickets"] if not t["draw"]}
    stored = {key:defaultdict(list) for key in ("tickets","alternative")}
    for key,items in stored.items():
        for t in previous[key]:
            items[t["event"]].append(t)

    def copy(symbol,digest,requests,offset):
        same = []
        for t in requests.values():
            prior = parents.get(t["event"])
            if t["draw"] or prior is None or cc.contract(prior)!=cc.contract(t,offset):
                continue
            assert previous["instruments"][symbol]["ohlc_sha256"]==digest
            assert all(t[k]==prior[k] for k in ("score","matches","model"))
            same.append(t["event"])
        keep = set(same)
        pending = {k:v for k,v in requests.items() if v["event"] not in keep}
        actual,alt = fallback(symbol,digest,pending,offset)
        for event in same:
            actual.extend(stored["tickets"][event])
            alt.extend(stored["alternative"][event])
        return actual,alt
    return copy


def run(root,feed,digest,producer,previous=None,previous_hash=None,*,partial_sources=None):
    import nautilus_trader
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    old = p.archive(cf.BASE/"okx26-chart-monday-capital.json.gz",cf.CAPITAL)
    extra = p.archive(mk.BASE/"okx26-chart-btc-capital.json.gz",mk.BTC)
    btc = p.archive(mk.BASE/"okx26-chart-btc.json.gz",bc.FEED)
    _,h1,rolling,current,supp,fees = rc.load()
    bc.attach(btc,fees,rolling)
    versions = [platform.python_version(),np.__version__,pd.__version__,nautilus_trader.__version__]
    inputs = [digest,cf.CAPITAL,mk.BTC,bc.FEED,uc.FEED,rc.l.LEDGER,rc.w.ROLLING,rc.EXTRA,
              c.FILES["funding"],rc.e.FUNDING_HASH]
    engine = dict(versions=versions,inputs=inputs,sources={q.name:o.sha(q) for q in map(Path,
                  [__file__,producer,nt.__file__,c.__file__,cap.__file__,uc.__file__,rc.__file__,
                   cc.__file__,mk.__file__,fv.__file__,cm.__file__])})
    assert (previous is None)==(previous_hash is None)
    if previous is not None:
        inputs.append(previous_hash)
    for item in (old,extra,h1,current,supp,previous):
        if item is None:
            continue
        assert item["engine"]["versions"]==versions
        assert item["engine"]["sources"]["nautilus_independent.py"]==engine["sources"]["nautilus_independent.py"]
        assert item["risk"]==[c.CAPITAL,c.SLOTS,c.RISK,c.CAP] and item["costs"]==[c.MAKER,c.TAKER,c.SLIP]
    assert {k:tuple(v) for k,v in feed["windows"].items()}==x.WINDOWS
    result = dict(engine=engine,risk=old["risk"],costs=old["costs"],seed=20261219,periods={})
    cache = engine
    if partial_sources:
        # Only a prior orchestration namespace may be resumed. The native
        # engine, actual requests, input bars and costs are still in each key.
        assert set(partial_sources)=={Path(__file__).name,Path(producer).name}
        cache = dict(engine,sources={**engine["sources"],**partial_sources})
        result["partial_sources"] = partial_sources
    caches = []
    for name in x.WINDOWS:
        existing = old["periods"][name]
        delta = extra["periods"][name]
        base = mc.joined(existing,delta["increment"])
        reference = {arm:{k:v["after"] for k,v in delta["accounts"][arm].items()} for arm in chart.ARMS}
        shared,common = None,set()
        prices = fees
        if name=="recent":
            prices = rolling["funding"]
            shared,common = rolling_reuse(result["periods"]["primary"],feed,rolling,fees)
            hour = mc.joined(current["periods"]["recent"],supp["supplemental"])
        else:
            hour = h1["periods"][name]
        reuse = rc.actuals(base,rc.actuals(hour,shared))
        if previous is not None:
            prior = previous["periods"][name]
            reference = prior["accounts"]
            reuse = same_cohort(prior,rc.actuals(prior,reuse))
        replay,used = cap.period(name,feed,prices,root,cache,arms=chart.ARMS,reuse=reuse,
                                 windows=x.WINDOWS,partial=True,tradables=feed["symbols"])
        assert common <= set(replay["reused"])
        caches.extend(used)
        inspect(name,replay,prices,rolling,reference)
        result["periods"][name] = replay
    return result,caches


def main(root):
    out = root/"okx26-four-hour-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    feed = p.archive(root/"okx26-four-hour.json.gz",FEED)
    result,caches = run(root,feed,FEED,__file__)
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for cache in caches:
        cache.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]))
