"""Value only new M4-B contracts with the original desk and chart receipts.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.hour_leader_capital <directory>
Each account keeps its original clock and other orders. The rolling H1 chart
uses the full unfiltered ledger captured for the occupied-slot bound.
"""
from pathlib import Path
import platform
import sys

import numpy as np
import pandas as pd

from . import capital as c
from . import chart_quarter as chart
from . import chart_quarter_capital as cq
from . import confirmation_capital as cc
from . import depth_capital as dc
from . import leaders as l
from . import monday_reclaim_capital as mc
from . import observe as o
from . import opposing_cloud as fv
from . import peers as p
from . import radar_capital as cap
from . import recent as u
from . import recent_capital as uc
from . import reclaim as x
from . import reclaim_capital as rc
from . import resonance as r

FEED = "477403964367b5f9e8bcbb3db60c7ba2902d2a0c5949459fd083f628e8a6f028"


def legacy(book):
    rows = [v for v in book["tickets"] if v["model"]=="M4-B"]
    assert all(not leg["ambiguous"] for t in rows for leg in t["legs"])
    return dict(tickets=rows,alternative=[],
                instruments={v["symbol"]:book["instruments"][v["symbol"]] for v in rows})


def apply(name,original,extra,fees,rolling):
    combined = mc.joined(original,extra)
    market,grid = (uc.marks(combined,rolling) if name=="recent" else
                   dc.market_for(name,combined["instruments"],fees))
    alt = {cap.key(t):t for t in combined["alternative"]}
    result = {}
    for arm in chart.ARMS:
        added = {t["event"] for t in extra["tickets"] if t["event"].startswith(arm+"/")}
        if not added:
            continue
        group = [t for t in combined["tickets"] if t["event"].startswith(arm+"/")]
        account = {}
        for label,items in cc.groups(group):
            base = [t for t in items if t["event"] not in added]
            before = fv.value(base,alt,market,grid)
            reference = original.get("accounts",{}).get(arm,{}).get(label)
            if reference:
                assert all(before[k]==v for k,v in reference.items() if k in before)
            after = fv.value(items,alt,market,grid)
            change = rc.delta(before,after,added)
            account[label] = dict(before=before,after=after,change=change)
        result[arm] = account
        print(name,arm,"increment",[(k,round(v["before"]["end"],2),round(v["after"]["end"],2),
              v["change"]["added"]) for k,v in account.items()],flush=True)
    return result


def bridge(earlier,rolling,events):
    """The same event may have a different expiry on Nov 30. Never reuse a truncated order."""
    times = earlier["window"][0]-288*o.FIVE
    current = {r["event"]:r for r in events}
    shared = {}
    for t in earlier["tickets"]:
        if t["draw"] or t["time"]<u.START+o.FIVE:
            continue
        entry = current[t["event"]]
        assert entry["entry_time"]==t["time"]
        if entry["expires"]==times+t["end_i"]*o.FIVE:
            shared[t["event"]]=t
        else:
            assert times+t["end_i"]*o.FIVE==u.SPLIT<entry["expires"]
    return uc.reuse_shared(earlier,rolling,shared,[current[k] for k in shared])


def run(root,feed,digest,chart_base=None,extra_inputs=()):
    import nautilus_trader
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    _,prior,rolling,now,supp,fees = rc.load()
    desk = p.archive(r.LEDGER/"okx26-capital.json.gz",r.INPUTS["ledger"])
    versions = [platform.python_version(),np.__version__,pd.__version__,nautilus_trader.__version__]
    engine = dict(versions=versions,inputs=[digest,l.LEDGER,x.wide.ROLLING,rc.EXTRA,r.INPUTS["ledger"],
                                           c.FILES["funding"],rc.e.FUNDING_HASH,*extra_inputs],
                  sources={q.name:o.sha(q) for q in map(Path,[__file__,nt.__file__,c.__file__,cap.__file__,
                                                              fv.__file__,cc.__file__,uc.__file__])})
    assert versions[:3]==desk["versions"]
    for data in (prior,now,supp,chart_base):
        if data is None:
            continue
        assert data["risk"]==[c.CAPITAL,c.SLOTS,c.RISK,c.CAP] and data["costs"]==[c.MAKER,c.TAKER,c.SLIP]
        assert data["engine"]["versions"]==versions
        assert data["engine"]["sources"]["nautilus_independent.py"]==engine["sources"]["nautilus_independent.py"]
    result = dict(engine=engine,risk=prior["risk"],costs=prior["costs"],seed=prior["seed"],periods={})
    caches = []
    for name in x.WINDOWS:
        if chart_base is not None:
            old = chart_base["periods"][name]
        elif name=="recent":
            old = mc.joined(now["periods"]["recent"],supp["supplemental"])
        else:
            old = prior["periods"][name]
        if name=="recent":
            prices = rolling["funding"]
            events = [r for b in feed["batches"] if b["period"]==name for r in b["rows"] if "levels" in r]
            reuse = cq.reuse(old,bridge(result["periods"]["primary"]["increment"],rolling,events))
        else:
            prices = fees
            reuse = cq.reuse(cq.assemble([old,legacy(desk["periods"][name])]))
        extra,used = cap.period(name,feed,prices,root,engine,arms=chart.ARMS,
                                reuse=reuse,windows=x.WINDOWS,partial=True)
        caches.extend(used)
        impact = apply(name,old,extra,prices,rolling) if extra["tickets"] else {}
        result["periods"][name] = dict(increment=extra,accounts=impact)
    return result,caches


def main(root):
    out = root/"okx26-hour-leader-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    data = p.archive(root/"okx26-hour-leader.json.gz",FEED)
    result,caches = run(root,data,FEED)
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for cache in caches:
        cache.unlink()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
