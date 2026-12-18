"""Compare native structural 5m and 15m charts on fixed separate accounts.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.structure_five_capital <directory>
The preset changes both clocks and event identities. No cross-chart or
cross-period strategy is entered. M2-D remains a warning without a trade.
"""
from collections import Counter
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
from . import chart_warning as w
from . import confirmation_capital as cc
from . import depth_capital as dc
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

FEED = "ac138a4555666ab98e9bee05d1892711ef2da5e358d098c6563daa6c1243fa83"
ARMS = ("V4.2","V4.2-both")


def available(rows):
    return [r for r in w.eligible(rows) if "levels" in r]


def inspect(name,book,reference,events,fees,rolling):
    market,grid = (uc.marks(book,rolling) if name=="recent" else
                   dc.market_for(name,book["instruments"],fees))
    alt = {cap.key(t):t for t in book["alternative"]}
    rows = {r["event"]:r for r in events}
    assert len(rows)==len(events)
    assert rows.keys()=={t["event"] for t in book["tickets"] if not t["draw"]}
    assert all(r["arm"] in ARMS and r["entry_time"]==r["t"]+o.FIVE for r in events)
    result = {}
    for label,items in cc.groups(book["tickets"]):
        if label=="matched":
            matched = {t["event"] for t in items}
        if label.startswith("random"):
            assert matched=={t["event"] for t in items}
        paths = {t["event"]:mk.fractions(t,market,grid) for t in items}
        assert len(paths)==len(items)
        union = mk.compute(items,paths)
        if label=="all":
            union.update(mk.weeks(items,paths,grid,union))
        result[label] = dict(union=union)
        for arm in ARMS:
            group = [t for t in items if rows[t["event"]]["arm"]==arm]
            account = fv.value(group,alt,market,grid)
            bound = mk.compute(group,paths)
            assert account["highest"]<=bound["peak"]<=union["peak"]+1e-5
            assert account["end"]<=bound["end"]<=union["end"]+1e-5
            prior = reference[label][arm]["account"]
            result[label][arm] = dict(account,bound=bound,attribution=fw.attribution(account,group,grid),
                prior={k:prior[k] for k in ("candidates","trades","end","highest","max_dd","win","components")},
                origins=dict(Counter(t["model"] for t in group)))
    book["groups"] = result
    book["extension"] = {}
    for arm in ARMS:
        r = result["all"][arm]
        extension = {k for k,e in rows.items() if e["arm"]==arm and e["model"]=="M1-C" and e["swept"]}
        tagged = [t for t in book["tickets"] if t["event"] in extension]
        book["extension"][arm] = cc.targets(tagged)
        print(name,arm,r["candidates"],r["trades"],round(r["max_dd"]*100,2),
              [round(v[arm]["end"],2) for v in result.values()],round(r["bound"]["peak"],2),
              book["extension"][arm]["all"],flush=True)
    print(name,"pooled upper",result["all"]["union"]["peak"],flush=True)


def main(root):
    import nautilus_trader
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    out = root/"okx26-structure-five-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    feed = p.archive(root/"okx26-structure-five.json.gz",FEED)
    assert feed["input"]==h.FEED and {k:tuple(v) for k,v in feed["windows"].items()}==x.WINDOWS
    data = dict(feed,batches=[dict(b,rows=available(b["rows"])) for b in feed["batches"]])
    old = p.archive(cf.BASE/"okx26-chart-monday-capital.json.gz",cf.CAPITAL)
    extra = p.archive(mk.BASE/"okx26-chart-btc-capital.json.gz",mk.BTC)
    btc = p.archive(mk.BASE/"okx26-chart-btc.json.gz",bc.FEED)
    warning = p.archive(lr.WARNING,lr.DIGEST)
    _,_,rolling,_,_,fees = rc.load()
    bc.attach(btc,fees,rolling)
    versions = [platform.python_version(),np.__version__,pd.__version__,nautilus_trader.__version__]
    inputs = [FEED,cf.CAPITAL,mk.BTC,bc.FEED,lr.DIGEST,uc.FEED,rc.EXTRA,c.FILES["funding"],rc.e.FUNDING_HASH]
    engine = dict(versions=versions,inputs=inputs,sources={q.name:o.sha(q) for q in map(Path,
        [__file__,nt.__file__,c.__file__,cap.__file__,cc.__file__,mk.__file__,fv.__file__,uc.__file__,
         rc.__file__,h.__file__,w.__file__,fw.__file__])})
    for ledger in (old,extra):
        assert ledger["engine"]["versions"]==warning["versions"]==versions
        assert ledger["engine"]["sources"]["nautilus_independent.py"]==o.sha(Path(nt.__file__))
        assert ledger["risk"]==warning["risk"]==[c.CAPITAL,c.SLOTS,c.RISK,c.CAP]
        assert ledger["costs"]==warning["costs"]==[c.MAKER,c.TAKER,c.SLIP]
    result = dict(engine=engine,risk=old["risk"],costs=old["costs"],seed=20261219,periods={})
    caches = []
    for name in x.WINDOWS:
        previous = mc.joined(old["periods"][name],extra["periods"][name]["increment"])
        shared,common,rates = None,set(),fees
        if name=="recent":
            rates = rolling["funding"]
            shared,common = h.rolling_reuse(result["periods"]["primary"],data,rolling,fees)
        book,used = cap.period(name,data,rates,root,engine,arms=(),reuse=rc.actuals(previous,shared),
                               windows=x.WINDOWS,partial=True,tradables=data["symbols"])
        caches.extend(used)
        assert common<=set(book["reused"])
        events = [r for b in data["batches"] if b["period"]==name for r in b["rows"]]
        inspect(name,book,warning["periods"][name],events,fees,rolling)
        result["periods"][name] = book
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for cache in caches:
        cache.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]))
