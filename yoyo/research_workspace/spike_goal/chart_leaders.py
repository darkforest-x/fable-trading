"""Check the fixed non-BTC top-two M4-A gate on the 15m warning-only ledger.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.chart_leaders <directory>
Use the original desk ordering and 24h ratio at the decision, never the next
5m execution price. Matching controls inherit the real decision, not their own rank.
"""
from pathlib import Path
import platform
import sys

import numpy as np
import pandas as pd

from . import capital as c
from . import chart_btc as b
from . import chart_btc_capital as bc
from . import chart_capacity as mk
from . import chart_cloud as cf
from . import chart_monday_capital as cm
from . import chart_quarter as chart
from . import chart_warning as w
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

WARNING = p.ROOT/"exp-spike-chart-warning-okx26-20261219-v1"/"okx26-chart-warning.json.gz"
DIGEST = "b18c9ab0d360dfe01e075ada6b77a4097287999ec91fcf82eb1756b1213d3e6d"


def position(peers,symbol,prices,i):
    """Closed 5m prices through the trigger and exactly 288 closes earlier."""
    assert b.BTC not in peers
    if symbol==b.BTC:
        return dict(symbol=symbol,rank=None,keep=False)
    row = l.rank(peers,symbol,prices,i)
    clipped = {s:prices[s][i-288:i+1] for s in peers}
    assert row==l.rank(peers,symbol,clipped,288)
    return dict(row,keep=row["rank"]<=2)


def ranks(name,feed,btc,market,grid):
    prices = {s:pair[0] for s,pair in market.items()}
    extra,events = {},{}
    start,end = x.WINDOWS[name]
    symbols = feed["symbols"]
    assert symbols==btc["symbols"] and symbols[0]==b.BTC
    for batch in feed["batches"]+btc["batches"]:
        if batch["period"]!=name:
            continue
        peers = [s for s in symbols[1:] if s not in batch["missing"]]
        for r in batch["rows"]:
            if "levels" not in r or r["model"]!="M4-A":
                continue
            t,s = r["t"],r["symbol"]
            assert t==r["msb"] and t%o.QUARTER==0 and t+o.FIVE==r["entry_time"]
            for sym in peers:
                if sym not in prices:
                    left = max(start,p.ready(feed["first"][sym]["5m"]))
                    data,extra[sym] = c.bars(sym,left,end)
                    offset = (left-start)//o.FIVE
                    assert np.array_equal(data.index.as_unit("ms").asi8,grid[offset:])
                    prices[sym] = np.pad(data.close.values,(offset,0),constant_values=np.nan)
            i = int(grid.searchsorted(t))
            assert grid[i]==t and grid[i-288]==t-p.DAY and prices[s][i]==r["close"]
            assert r["event"] not in events and prices[s][i+1]==r["entry"]
            events[r["event"]] = dict(position(peers,s,prices,i),t=t,week=batch["week"],score=r["score"])
    return events,extra


def selected(items,events):
    return [t for t in items if t["model"]!="M4-A" or events[t["event"]]["keep"]]


def examine(name,book,reference,feed,btc,fees,rolling):
    market,grid = (uc.marks(book,rolling) if name=="recent" else
                   dc.market_for(name,book["instruments"],fees))
    events,extra = ranks(name,feed,btc,market,grid)
    assert set(events)=={t["event"] for t in book["tickets"] if not t["draw"] and t["model"]=="M4-A"}
    print(name,"M4-A",len(events),sum(r["keep"] for r in events.values()),"added peers",len(extra),flush=True)
    alt = {cap.key(t):t for t in book["alternative"]}
    results = {}
    for label,items in cc.groups(w.eligible(book["tickets"])):
        kept = selected(items,events)
        if label=="matched":
            matched = {t["event"] for t in kept}
        if label.startswith("random"):
            assert matched=={t["event"] for t in kept}
        paths = {t["event"]:mk.fractions(t,market,grid) for t in kept}
        assert len(paths)==len(kept)
        summary = {}
        for arm in (*chart.ARMS,"union"):
            original = [t for t in items if arm=="union" or t["event"].startswith(arm+"/")]
            retained = selected(original,events)
            prior = reference[label][arm]
            assert len(original)==prior["ceiling"]["n"]
            bound = mk.compute(retained,paths)
            assert all(bound[k]<=prior["ceiling"][k]+1e-5 for k in ("end","peak"))
            row = dict(ceiling=bound,dropped=len(original)-len(retained),prior_peak=prior["ceiling"]["peak"])
            if arm!="union":
                before = fv.value(original,alt,market,grid)
                assert before==prior["account"]
                after = fv.value(retained,alt,market,grid)
                assert after["end"]<=bound["end"] and after["highest"]<=bound["peak"]
                row.update(account=after,prior_end=before["end"],change=rc.delta(before,after,set()))
            elif label=="all":
                row.update(mk.weeks(retained,paths,grid,bound))
            summary[arm] = row
        results[label] = summary
        print(name,label,[round(summary[a]["account"]["end"],2) for a in chart.ARMS],
              "union peak limit",round(summary["union"]["ceiling"]["peak"],2),flush=True)
    return dict(groups=results,events=events,extra=extra)


def main(root):
    import nautilus_trader
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    out = root/"okx26-chart-leaders.json.gz"
    if out.exists():
        raise FileExistsError(out)
    feed = p.archive(cf.BASE/"okx26-chart-monday.json.gz",cm.FEED)
    old = p.archive(cf.BASE/"okx26-chart-monday-capital.json.gz",cf.CAPITAL)
    extra = p.archive(mk.BASE/"okx26-chart-btc-capital.json.gz",mk.BTC)
    btc = p.archive(mk.BASE/"okx26-chart-btc.json.gz",bc.FEED)
    prior = p.archive(WARNING,DIGEST)
    _,_,rolling,_,_,fees = rc.load()
    bc.attach(btc,fees,rolling)
    versions = [platform.python_version(),np.__version__,pd.__version__,nautilus_trader.__version__]
    assert versions==prior["versions"]
    for ledger in (old,extra):
        assert ledger["engine"]["versions"]==versions
        assert ledger["engine"]["sources"]["nautilus_independent.py"]==o.sha(Path(nt.__file__))
        assert ledger["risk"]==[c.CAPITAL,c.SLOTS,c.RISK,c.CAP] and ledger["costs"]==[c.MAKER,c.TAKER,c.SLIP]
    periods = {}
    for name in x.WINDOWS:
        book = mc.joined(old["periods"][name],extra["periods"][name]["increment"])
        periods[name] = examine(name,book,prior["periods"][name],feed,btc,fees,rolling)
    shared = {k:r for k,r in periods["primary"]["events"].items() if r["t"]>=u.START}
    assert shared=={k:r for k,r in periods["recent"]["events"].items() if r["t"]<u.SPLIT}
    result = dict(inputs=[DIGEST,cm.FEED,*prior["inputs"]],versions=versions,risk=old["risk"],
                  costs=old["costs"],periods=periods,shared=len(shared))
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
