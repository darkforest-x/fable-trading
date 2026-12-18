"""Check the M1 family alone, using the two earlier native four-hour receipts.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.four_range <directory>
Keep the A/B continuation variants as well as C/D reversals. Tagged M1-C
payments are a separate diagnostic of the same independent order ledger.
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
from . import confirmation_capital as cc
from . import depth_capital as dc
from . import four_retest as f
from . import four_retest_capital as fc
from . import observe as o
from . import opposing_cloud as fv
from . import peers as p
from . import radar_capital as cap
from . import recent_capital as uc
from . import reclaim as x
from . import reclaim_capital as rc

BASE = p.ROOT/"exp-spike-four-retest-okx26-20261219-v1"
LEDGER = "cdf23ceece5b427921ffbd9910168cd60756fd0dc8c339241ebde1acb8d89804"


def kept(rows):
    return [r for r in rows if r["model"] in ("M1-A","M1-B","M1-C","M1-D")]


def tag(rows):
    return {r["event"] for r in rows if r["model"]=="M1-C" and r["swept"] and "levels" in r}


def inspect(name,feed,book,fees,rolling):
    market,grid = (uc.marks(book,rolling) if name=="recent" else
                   dc.market_for(name,book["instruments"],fees))
    alt = {cap.key(t):t for t in book["alternative"]}
    rows = [r for b in feed["batches"] if b["period"]==name for r in b["rows"] if "levels" in r]
    assert {r["event"] for r in rows}=={t["event"] for t in book["tickets"] if not t["draw"]}
    lower = tag(rows)
    results = {}
    for arm in chart.ARMS:
        tickets = [t for t in book["tickets"] if t["event"].startswith(arm+"/")]
        accounts = {}
        for label,items in cc.groups(tickets):
            prior = book["accounts"][arm][label]
            before = fv.value(items,alt,market,grid)
            assert all(before[k]==prior[k] for k in before)
            chosen = kept(items)
            current = fv.value(chosen,alt,market,grid)
            paths = {t["event"]:mk.fractions(t,market,grid) for t in chosen}
            upper = mk.compute(chosen,paths)
            assert current["highest"]<=upper["peak"] and current["end"]<=upper["end"]
            assert upper["peak"]<=book["limits"][label][arm]["peak"]+1e-6
            by_model = Counter()
            for t in current["accepted"]:
                by_model[t["model"]] += t["net"]
            assert abs(sum(by_model.values())+c.CAPITAL-current["end"])<1e-6
            accounts[label] = dict(current,models=dict(by_model),prior_end=before["end"],
                                   bound=upper,change=rc.delta(before,current,set()))
        targets = cc.targets([t for t in tickets if t["event"] in lower])
        results[arm] = dict(accounts=accounts,lower=targets)
        a = accounts["all"]
        print(name,arm,a["candidates"],a["trades"],round(a["max_dd"],4),
              [round(v["end"],2) for v in accounts.values()],round(a["bound"]["peak"],2),flush=True)
    return results


def main(root):
    import nautilus_trader
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    out = root/"okx26-four-range.json.gz"
    if out.exists():
        raise FileExistsError(out)
    original = p.archive(f.BASE/"okx26-four-hour-capital.json.gz",fc.ORIGINAL)
    early = p.archive(BASE/"okx26-four-retest-capital.json.gz",LEDGER)
    btc = p.archive(mk.BASE/"okx26-chart-btc.json.gz",bc.FEED)
    _,_,rolling,_,_,fees = rc.load()
    bc.attach(btc,fees,rolling)
    versions = [platform.python_version(),np.__version__,pd.__version__,nautilus_trader.__version__]
    result = dict(inputs=[fc.ORIGINAL,LEDGER,*early["engine"]["inputs"],f.FEED],
                  versions=versions,risk=original["risk"],costs=original["costs"],periods={})
    for clock,signals,ledger in [
        ("four",p.archive(f.BASE/"okx26-four-hour.json.gz",f.FEED),original),
        ("retest",p.archive(BASE/"okx26-four-retest.json.gz",fc.FEED),early)
    ]:
        assert ledger["engine"]["versions"]==versions
        assert ledger["engine"]["sources"]["nautilus_independent.py"]==o.sha(Path(nt.__file__))
        assert ledger["risk"]==[c.CAPITAL,c.SLOTS,c.RISK,c.CAP] and ledger["costs"]==[c.MAKER,c.TAKER,c.SLIP]
        for name in x.WINDOWS:
            result["periods"].setdefault(name,{})[clock] = inspect(name,signals,ledger["periods"][name],fees,rolling)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
