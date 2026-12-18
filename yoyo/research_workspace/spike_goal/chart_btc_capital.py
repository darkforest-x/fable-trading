"""Price BTC once in Nautilus and add it to each unmodified Mac chart account.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.chart_btc_capital <directory>
Reuse shared native executions only after verifying identical marks, funding,
orders and deadline. Preserve control clocks for all existing instruments.
"""
from pathlib import Path
import platform
import sys

import numpy as np
import pandas as pd

from . import capital as c
from . import chart_btc as b
from . import chart_cloud as cf
from . import chart_monday_capital as cm
from . import chart_quarter as chart
from . import hour_leader_capital as hc
from . import observe as o
from . import peers as p
from . import radar_capital as cap
from . import recent as u
from . import recent_capital as uc
from . import reclaim as x
from . import reclaim_capital as rc

FEED = "bc058cb343ccd172cdef985eda95e0395b858e29e56dbfff884c28c1fc100bc2"


def attach(feed,fees,rolling):
    assert feed["increment"]==[b.BTC] and feed["symbols"][0]==b.BTC
    assert b.BTC not in fees and b.BTC not in rolling["hashes"] and b.BTC not in rolling["funding"]
    fees[b.BTC] = feed["funding"]["earlier"]
    rolling["funding"][b.BTC] = feed["funding"]["rolling"]
    rolling["hashes"][b.BTC] = c.bars(b.BTC,u.START,u.END)[1]


def run(root,feed,digest,base,original,producer):
    import nautilus_trader
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    _,_,rolling,_,_,fees = rc.load()
    attach(feed,fees,rolling)
    versions = [platform.python_version(),np.__version__,pd.__version__,nautilus_trader.__version__]
    engine = dict(versions=versions,inputs=[digest,original,uc.FEED,rc.EXTRA,c.FILES["funding"],rc.e.FUNDING_HASH],
                  sources={q.name:o.sha(q) for q in map(Path,[producer,__file__,nt.__file__,c.__file__,
                       cap.__file__,uc.__file__,rc.__file__,hc.__file__,hc.fv.__file__,cm.__file__])})
    assert base["engine"]["versions"]==versions and base["seed"]==20261219
    assert base["engine"]["sources"]["nautilus_independent.py"]==engine["sources"]["nautilus_independent.py"]
    assert base["risk"]==[c.CAPITAL,c.SLOTS,c.RISK,c.CAP] and base["costs"]==[c.MAKER,c.TAKER,c.SLIP]
    assert {k:tuple(v) for k,v in feed["windows"].items()}==x.WINDOWS
    result = dict(engine=engine,risk=base["risk"],costs=base["costs"],seed=base["seed"],periods={})
    caches = []
    for name in x.WINDOWS:
        before = base["periods"][name]
        shared = None
        prices = fees
        if name=="recent":
            prices = rolling["funding"]
            earlier = result["periods"]["primary"]["increment"]
            events = [r for z in feed["batches"] if z["period"]==name for r in z["rows"] if "levels" in r]
            first,common = cm.portable(earlier,events,set(feed["validation"]["extended"]))
            shared = uc.reuse_shared(earlier,rolling,first,common,rates=fees)
        extra,used = cap.period(name,feed,prices,root,engine,arms=chart.ARMS,reuse=shared,
                                windows=x.WINDOWS,partial=True,tradables=feed["increment"])
        if shared:
            assert set(extra["reused"])==set(first)
        caches.extend(used)
        impact = hc.apply(name,before,extra,prices,rolling)
        result["periods"][name] = dict(increment=extra,accounts=impact)
    return result,caches


def main(root):
    out = root/"okx26-chart-btc-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    feed = p.archive(root/"okx26-chart-btc.json.gz",FEED)
    base = p.archive(cf.BASE/"okx26-chart-monday-capital.json.gz",cf.CAPITAL)
    assert feed["input"]==cm.FEED
    result,caches = run(root,feed,FEED,base,cf.CAPITAL,__file__)
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for cache in caches:
        cache.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]))
