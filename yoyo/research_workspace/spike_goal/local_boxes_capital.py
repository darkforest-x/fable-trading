"""Settle the two existing V4.2 modes with same-period structures.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.local_boxes_capital <directory> <period> <feed sha256>
Each run changes only the mother reference option at its own chart period.
Use registered identical contract cohorts before requesting new native fills.
"""
from pathlib import Path
import platform
import sys

import numpy as np
import pandas as pd

from . import capital as c
from . import chart_btc_capital as bc
from . import chart_capacity as mk
from . import chart_cloud as cf
from . import chart_leaders as lr
from . import chart_monday_capital as cm
from . import chart_quarter_capital as cq
from . import confirmation_capital as cc
from . import four_hour_capital as h
from . import four_warning as fw
from . import monday_reclaim_capital as mc
from . import observe as o
from . import opposing_cloud as fv
from . import peers as p
from . import radar_capital as cap
from . import recent_capital as uc
from . import reclaim as x
from . import reclaim_capital as rc
from . import structure_five_capital as a

FIVE = p.ROOT/"exp-spike-structure-five-okx26-20261219-v1"/"okx26-structure-five-capital.json.gz"
FIVE_LEDGER = "6e3e2248ac4ee313174dc3c50a8a7c7a36a1975e1a64ea09f2c1de9971abc2ba"
FIRST_ROUTER = "6f9c85188494740f7245ab554fb92a7e3d693a8b691f349cb95e01647da8d67d"


def executable(feed):
    """Apply the existing strict order test on the native request grid.

    An arithmetic midpoint can exceed the quote by one binary ULP, then
    equal it on the order grid. Never move the target to force eligibility.
    """
    batches,excluded = [],[]
    for batch in feed["batches"]:
        rows = []
        for r in a.available(batch["rows"]):
            price = r["entry"]
            digits = 10 if r["symbol"]=="PEPE-USDT-SWAP" else 7
            stop,first,last = [round(v*price/price,digits) for v in r["levels"]]
            assert r["side"]*(price-stop)>0 and r["side"]*(last-first)>=0
            if r["side"]*(first-price)<=0:
                excluded.append(dict(period=batch["period"],event=r["event"],price=price,
                                     raw=r["levels"][1],rounded=first,reason="no_positive_target_distance"))
                continue
            rows.append(r)
        batches.append(dict(batch,rows=rows))
    return dict(feed,batches=batches),excluded


def reference(period):
    if period=="m5":
        prior = p.archive(FIVE,FIVE_LEDGER)
        accounts = {name:{key:{arm:dict(account=record[arm]) for arm in a.ARMS}
                         for key,record in book["groups"].items()} for name,book in prior["periods"].items()}
        return prior["periods"],accounts,[prior],[FIVE_LEDGER],a.FEED
    if period=="m15":
        old = p.archive(cf.BASE/"okx26-chart-monday-capital.json.gz",cf.CAPITAL)
        extra = p.archive(mk.BASE/"okx26-chart-btc-capital.json.gz",mk.BTC)
        warning = p.archive(lr.WARNING,lr.DIGEST)
        base = {name:mc.joined(old["periods"][name],extra["periods"][name]["increment"]) for name in x.WINDOWS}
        return base,warning["periods"],[old,extra],[cf.CAPITAL,mk.BTC,lr.DIGEST],[cm.FEED,bc.FEED]
    raise ValueError("Unknown chart period")


def audit(book,previous):
    real = [t for t in book["tickets"] if not t["draw"]]
    prior = {cc.contract(t) for t in previous["tickets"] if not t["draw"]}
    assert all(t["event"] in book["reused"] for t in real if cc.contract(t) in prior)
    assert all(t["model"]!="M2-D" for t in real)
    return dict(common=sum(cc.contract(t) in prior for t in real),native=len(real)-len(book["reused"]),
                unique=len({cc.contract(t) for t in real}))


def run(root,period,digest):
    import nautilus_trader
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    slug = {"m5":"five","m15":"quarter"}[period]
    out = root/f"okx26-local-{slug}-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    feed = p.archive(root/f"okx26-local-{slug}.json.gz",digest)
    baseline,accounts,ledgers,inputs,parent = reference(period)
    assert feed["input"]==parent and feed["period"]==period
    assert {k:tuple(v) for k,v in feed["windows"].items()}==x.WINDOWS
    data,excluded = executable(feed)
    print("Non-executable native quotes",excluded,flush=True)
    btc = p.archive(mk.BASE/"okx26-chart-btc.json.gz",bc.FEED)
    _,_,rolling,_,_,fees = rc.load()
    bc.attach(btc,fees,rolling)
    versions = [platform.python_version(),np.__version__,pd.__version__,nautilus_trader.__version__]
    inputs = [digest,*inputs,bc.FEED,uc.FEED,rc.EXTRA,c.FILES["funding"],rc.e.FUNDING_HASH]
    engine = dict(versions=versions,inputs=inputs,sources={q.name:o.sha(q) for q in map(Path,
        [__file__,nt.__file__,c.__file__,cap.__file__,cc.__file__,mk.__file__,fv.__file__,uc.__file__,
         rc.__file__,h.__file__,a.__file__,fw.__file__,cq.__file__])})
    for ledger in ledgers:
        assert ledger["engine"]["versions"]==versions
        assert ledger["engine"]["sources"]["nautilus_independent.py"]==o.sha(Path(nt.__file__))
        assert ledger["risk"]==[c.CAPITAL,c.SLOTS,c.RISK,c.CAP]
        assert ledger["costs"]==[c.MAKER,c.TAKER,c.SLIP]
    # Keep the first partial 15m run's cache namespace. cap.period still
    # hashes every native order, fees, data and engine version. The artifact
    # records the actual producer above, separately from this cache key.
    cache_key = engine
    if period=="m15":
        sources = dict(engine["sources"])
        sources[Path(__file__).name] = FIRST_ROUTER
        cache_key = dict(engine,sources=sources)
    result = dict(engine=engine,risk=ledger["risk"],costs=ledger["costs"],seed=20261219,chart=period,
                  periods={},excluded=excluded,cache_namespace=cache_key["sources"][Path(__file__).name])
    caches = []
    for name in x.WINDOWS:
        previous = baseline[name]
        shared,common,rates = None,set(),fees
        if name=="recent":
            rates = rolling["funding"]
            shared,common = h.rolling_reuse(result["periods"]["primary"],data,rolling,fees)
        book,used = cap.period(name,data,rates,root,cache_key,arms=(),reuse=cq.reuse(previous,shared),
                               windows=x.WINDOWS,partial=True,tradables=data["symbols"])
        caches.extend(used)
        assert common<=set(book["reused"])
        events = [r for b in data["batches"] if b["period"]==name for r in b["rows"]]
        book["contracts"] = audit(book,previous)
        a.inspect(name,book,accounts[name],events,fees,rolling)
        result["periods"][name] = book
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for cache in caches:
        cache.unlink()


if __name__=="__main__":
    run(Path(sys.argv[1]),sys.argv[2],sys.argv[3])
