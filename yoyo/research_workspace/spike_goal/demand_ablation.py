"""Measure M4-A's marginal contribution against flat capacity at the same clocks.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.demand_ablation <directory>
Post hoc attribution only. Require identical retained parents, controls and
secondary paths from both independently verified baselines.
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
from . import chart_quarter as chart
from . import chart_warning as w
from . import confirmation_capital as cc
from . import depth_capital as dc
from . import four_demand_capital as a
from . import four_range as fr
from . import four_warning as fw
from . import monday_reclaim_capital as mc
from . import observe as o
from . import opposing_cloud as fv
from . import peers as p
from . import radar_capital as cap
from . import recent_capital as uc
from . import reclaim as x
from . import reclaim_capital as rc

FOUR = "9906f06f65d8fe1758173560b497ea5bb69c6a0d798667941d8d824eda019762"
QUARTER = "a7fbfde7282ff6bdc16acde9e78d8c1633cb185d9f4be5c858905d08ca0405b0"
INPUTS = {"4H":(Path("experiments/active/exp-spike-four-demand-okx26-20261219-v1/okx26-four-demand-capital.json.gz"),FOUR),"15m":(Path("experiments/active/exp-spike-chart-demand-okx26-20261219-v1/okx26-chart-demand-capital.json.gz"),QUARTER)}


def omit(items):
    return [t for t in w.eligible(items) if t["model"]!="M4-A"]


def load():
    import nautilus_trader
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    original = p.archive(fr.BASE/"okx26-four-retest-capital.json.gz",fr.LEDGER)
    quarter = p.archive(cf.BASE/"okx26-chart-monday-capital.json.gz",cf.CAPITAL)
    extra = p.archive(mk.BASE/"okx26-chart-btc-capital.json.gz",mk.BTC)
    demand = {k:p.archive(path,digest) for k,(path,digest) in INPUTS.items()}
    versions = [platform.python_version(),np.__version__,pd.__version__,nautilus_trader.__version__]
    for ledger in (original,quarter,extra,*demand.values()):
        assert ledger["engine"]["versions"]==versions
        assert ledger["engine"]["sources"]["nautilus_independent.py"]==o.sha(Path(nt.__file__))
        assert ledger["risk"]==[c.CAPITAL,c.SLOTS,c.RISK,c.CAP] and ledger["costs"]==[c.MAKER,c.TAKER,c.SLIP]
    btc = p.archive(mk.BASE/"okx26-chart-btc.json.gz",bc.FEED)
    _,_,rolling,_,_,fees = rc.load()
    bc.attach(btc,fees,rolling)
    old = {"4H":original["periods"],"15m":{name:mc.joined(quarter["periods"][name],
                extra["periods"][name]["increment"]) for name in x.WINDOWS}}
    result = dict(inputs=[FOUR,QUARTER,fr.LEDGER,cf.CAPITAL,mk.BTC,bc.FEED,uc.FEED,rc.EXTRA,
                          c.FILES["funding"],rc.e.FUNDING_HASH],versions=versions,risk=original["risk"],
                  costs=original["costs"],periods={})
    return result,demand,old,fees,rolling


def combined(name,prior,record,fees,rolling):
    book = a.replace(prior,record["increment"])
    for k in ("tickets","alternative"):
        assert omit(book[k])==omit(prior[k])
    market,grid = (uc.marks(book,rolling) if name=="recent" else
                   dc.market_for(name,book["instruments"],fees))
    alt = {cap.key(t):t for t in book["alternative"]}
    return book,market,grid,alt


def effect(items,alt,market,grid,ref):
    before = fv.value(items,alt,market,grid)
    assert all(before[k]==ref[k] for k in before)
    kept = omit(items)
    now = fv.value(kept,alt,market,grid)
    removed = sum(t["net"] for t in before["accepted"] if t["model"]=="M4-A")
    assert abs(removed-ref["impact"]["net"])<1e-6
    bound = mk.compute(kept,{t["event"]:mk.fractions(t,market,grid) for t in kept})
    assert now["highest"]<=bound["peak"]<=ref["bound"]["peak"]+1e-5
    delta = rc.delta(before,now,set())
    return dict(now,attribution=fw.attribution(now,kept,grid),bound=bound,immediate=ref["prior_end"],
                delayed=before["end"],removed=removed,reallocation=delta["delta"]+removed,delta=delta)


def main(root):
    out = root/"okx26-demand-ablation.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,demand,old,fees,rolling = load()
    for clock,ledger in demand.items():
        for name in x.WINDOWS:
            record = ledger["periods"][name]
            book,market,grid,alt = combined(name,old[clock][name],record,fees,rolling)
            dest = result["periods"].setdefault(name,{}).setdefault(clock,{})
            for arm in chart.ARMS:
                items = w.eligible([t for t in book["tickets"] if t["event"].startswith(arm+"/")])
                groups = {}
                for label,rows in cc.groups(items):
                    if label=="matched":
                        matched = {t["event"] for t in omit(rows)}
                    if label.startswith("random"):
                        assert matched=={t["event"] for t in omit(rows)}
                    groups[label] = effect(rows,alt,market,grid,record["groups"][label][arm])
                dest[arm] = groups
                r = groups["all"]
                print(clock,name,arm,r["trades"],round(r["max_dd"]*100,2),
                      [round(v["end"],2) for v in groups.values()],round(r["reallocation"],2),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
