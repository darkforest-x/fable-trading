"""Separate M2-D warnings from native 4H accounts before attributing clock gains.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.four_warning <directory>
Both archived clocks retain their own matched draws. Cash attribution uses
the realized net on admitted parents only and never filters by contribution.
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
from . import chart_quarter as chart
from . import chart_warning as w
from . import confirmation_capital as cc
from . import depth_capital as dc
from . import four_range as fr
from . import four_retest as f
from . import four_retest_capital as fc
from . import observe as o
from . import opposing_cloud as fv
from . import peers as p
from . import radar_capital as cap
from . import recent_capital as uc
from . import reclaim as x
from . import reclaim_capital as rc


def attribution(account,tickets,grid):
    """Group realized net by symbol, expiry timestamp and model, preserving control clocks."""
    index = {t["event"]:t for t in tickets}
    assert len(index)==len(tickets)
    by_symbol,by_expiry,by_model = Counter(),Counter(),Counter()
    for a in account["accepted"]:
        t = index[a["event"]]
        assert t["model"]==a["model"]!="M2-D"
        by_symbol[t["symbol"]] += a["net"]
        by_expiry[str(int(grid[t["end_i"]]))] += a["net"]
        by_model[a["model"]] += a["net"]
    for category in (by_symbol,by_expiry,by_model):
        assert abs(c.CAPITAL+sum(category.values())-account["end"])<1e-6
    return dict(symbol=dict(by_symbol),expiry=dict(by_expiry),model=dict(by_model))


def identify(name,book,fees,rolling):
    market,grid = (uc.marks(book,rolling) if name=="recent" else
                   dc.market_for(name,book["instruments"],fees))
    alt = {cap.key(t):t for t in book["alternative"]}
    result = {}
    for arm in chart.ARMS:
        tickets = [t for t in book["tickets"] if t["event"].startswith(arm+"/")]
        groups = {}
        for label,items in cc.groups(tickets):
            before = fv.value(items,alt,market,grid)
            reference = book["accounts"][arm][label]
            assert all(before[k]==reference[k] for k in before)
            chosen = w.eligible(items)
            if label=="matched":
                matched = {t["event"] for t in chosen}
            if label.startswith("random"):
                assert matched=={t["event"] for t in chosen}
            account = fv.value(chosen,alt,market,grid)
            traces = {t["event"]:mk.fractions(t,market,grid) for t in chosen}
            bound = mk.compute(chosen,traces)
            assert account["highest"]<=bound["peak"]<=book["limits"][label][arm]["peak"]+1e-5
            assert account["end"]<=bound["end"]<=book["limits"][label][arm]["end"]+1e-5
            removed = [t for t in before["accepted"] if t["model"]=="M2-D"]
            groups[label] = dict(account,bound=bound,attribution=attribution(account,chosen,grid),
                                 prior_end=before["end"],warning_trades=len(removed),
                                 warning_net=sum(t["net"] for t in removed),delta=rc.delta(before,account,set()))
        result[arm] = groups
        a = groups["all"]
        print(name,arm,a["warning_trades"],a["trades"],round(a["max_dd"]*100,2),
              [round(v["end"],2) for v in groups.values()],round(a["bound"]["peak"],2),flush=True)
    return result


def main(root):
    import nautilus_trader
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    out = root/"okx26-four-warning.json.gz"
    if out.exists():
        raise FileExistsError(out)
    original = p.archive(f.BASE/"okx26-four-hour-capital.json.gz",fc.ORIGINAL)
    early = p.archive(fr.BASE/"okx26-four-retest-capital.json.gz",fr.LEDGER)
    btc = p.archive(mk.BASE/"okx26-chart-btc.json.gz",bc.FEED)
    _,_,rolling,_,_,fees = rc.load()
    bc.attach(btc,fees,rolling)
    versions = [platform.python_version(),np.__version__,pd.__version__,nautilus_trader.__version__]
    result = dict(inputs=[fr.LEDGER,*early["engine"]["inputs"]],versions=versions,
                  risk=original["risk"],costs=original["costs"],periods={})
    for clock,ledger in (("four",original),("retest",early)):
        assert ledger["engine"]["versions"]==versions
        assert ledger["engine"]["sources"]["nautilus_independent.py"]==o.sha(Path(nt.__file__))
        assert ledger["risk"]==[c.CAPITAL,c.SLOTS,c.RISK,c.CAP] and ledger["costs"]==[c.MAKER,c.TAKER,c.SLIP]
        for name in x.WINDOWS:
            result["periods"].setdefault(name,{})[clock] = identify(name,ledger["periods"][name],fees,rolling)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
