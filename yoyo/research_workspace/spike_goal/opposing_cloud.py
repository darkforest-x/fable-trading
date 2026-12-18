"""One historical M1 admission contrast using first-visible opposing M3 contexts.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.opposing_cloud <directory>
Signals and execution receipts are immutable. Later context outcomes are never
used here. Retain the paired draw of the original event for every control.
"""
from collections import defaultdict
import json
from pathlib import Path
import platform
import subprocess
import sys

import numpy as np
import pandas as pd

from . import capacity as k
from . import capital as c
from . import chart_cloud as cf
from . import chart_monday_capital as cm
from . import chart_quarter as chart
from . import confirmation_capital as cc
from . import depth_capital as dc
from . import observe as o
from . import peers as p
from . import radar_capital as cap
from . import recent as u
from . import recent_capital as uc
from . import reclaim as x
from . import reclaim_capital as rc

WATCHES = p.ROOT/"exp-spike-chart-cloud-okx26-20261219-v1"/"okx26-chart-cloud.json.gz"
TRACE = "697dcbed4dd64b2845f2fd54354bc114d3c63985b5085295f5a295e056331af7"


def setup_id(event,week):
    return week,event.rsplit("/",2)[0]


def contexts(batches,name):
    result = defaultdict(list)
    for b in batches:
        if b["period"]!=name:
            continue
        for w in b["watches"]:
            edge = w["box"]["high" if w["side"]>0 else "low"]
            result[setup_id(w["event"],b["week"])].append(
                dict(t=w["t"],side=w["side"],edge=edge,event=w["event"]))
    return result


def opening(signals,name,plans):
    """Warm the NY week before opening cash. Ignore pre-window trade eligibility."""
    left = x.WINDOWS[name][0]
    batches = [b for b in signals["batches"] if b["period"]==name and b["start"]<left
               and not b.get("monday")]
    assert len(batches)==1
    b, = batches
    week = b["week"]
    wanted = [t for t in plans if t["week"]==week and t["model"].startswith("M1-")]
    if not wanted:
        return []
    packets = [b]
    # V3 has no Monday context. Both H1 pivots must exist for a Monday V4 context.
    if any(t["arm"]!="V3" and max(map(float,t["event"].split("/")[2:4]))*1000 <= b["start"]+p.DAY
           for t in wanted):
        earlier = next(z for z in signals["batches"] if z.get("monday") and z["week"]==week)
        assert earlier["cutoff"]==b["start"]+p.DAY<left and b["missing"]==earlier["missing"]
        packets.insert(0,earlier)
    _,fw,_ = o.load_adapter()
    frozen = p.archive(p.REVIEWS,p.INPUTS["reviews"])
    for file,digest in frozen["sources"].items():
        if file!="swift":
            assert o.sha(o.SOURCE/file)==digest
    symbols = tuple(s for s in signals["symbols"] if s not in b["missing"])
    targets = {setup_id(t["event"],week) for t in wanted}
    records = {}
    for batch in packets:
        bars = cf.read(batch,symbols,fw,batch["cutoff"],True)
        for r in batch["rows"]:
            if not r["model"].startswith("M3") or r["t"]>=left or r["event"] in records:
                continue
            if setup_id(r["event"],week) not in targets:
                continue
            _,event = cf.context(dict(r,skip="no_plan"),b["start"],bars[r["symbol"]])
            records[r["event"]] = dict(week=week,t=r["t"],side=r["side"],edge=event["msb"],
                                        event=r["event"],source=batch["feed_sha"])
    return list(records.values())


def warmed(history,first):
    result = defaultdict(list)
    for r in first:
        key = setup_id(r["event"],r["week"])
        result[key].append({k:r[k] for k in ("event","t","edge","side")})
    seen = {r["event"] for r in first}
    for key,items in history.items():
        result[key].extend(r for r in items if r["event"] not in seen)
    return result


def decide(plan, observations, prices, grid):
    """The visible M3 direction, same NY week/range and last closed H1 at the M1 decision."""
    t = plan["t"]
    side = plan["side"]
    if not plan["model"].startswith("M1-"):
        return dict(skip=False,state="other")
    eligible = [r for r in observations if r["t"]<=t and r["side"]==-side]
    if not eligible:
        return dict(skip=False,state="no_opposing_break")
    w = max(eligible,key=lambda r:r["t"])
    stamp = t//k.H*k.H
    if stamp < w["t"]:
        return dict(skip=False,state="no_hour_since",source=w)
    pos = int(grid.searchsorted(stamp))
    assert grid[pos]==stamp and stamp<=t and np.isfinite(prices[pos])
    outside = bool(w["side"]*(prices[pos]-w["edge"])>0)
    return dict(skip=outside,state="outside" if outside else "returned",source=w,at=stamp,close=prices[pos])


def flags(plans, history, market, grid):
    result = {}
    for r in plans:
        data = history.get(setup_id(r["event"],r["week"]),[])
        prices = market[r["symbol"]][0]
        end = int(grid.searchsorted(r["t"]))+1
        assert grid[end-1]==r["t"] and r["t"] + o.FIVE == r["entry_time"] and prices[end-1]==r["close"]
        saved = decide(r,data,prices,grid)
        assert saved==decide(r,[v for v in data if v["t"]<=r["t"]],prices[:end],grid[:end])
        assert r["event"] not in result
        result[r["event"]] = saved
    return result


def value(group,alt,market,grid):
    actual = c.allocate(group,market,grid,sample_at=slice(None))
    equity = actual.pop("sampled_equity")
    stress = c.allocate(cap.downside(group,alt),market,grid)
    taken = {a["event"] for a in actual["accepted"]}
    return dict(actual,candidates=len(group),highest=float(equity.max()),highest_time=int(grid[equity.argmax()]),
                ambiguous=sum(cap.key(t) in alt and t["event"] in taken for t in group),
                stress={k:stress[k] for k in ("end","max_dd","trades")})


def period(name, original, plans, history, fees, rolling, first):
    market,grid = (uc.marks(original,rolling) if name=="recent" else
                   dc.market_for(name,original["instruments"],fees))
    cold = flags(plans,history,market,grid)
    marked = flags(plans,warmed(history,first),market,grid)
    differences = {key:v for key,v in cold.items() if v!=marked[key]}
    assert marked.keys()=={t["event"] for t in original["tickets"] if not t["draw"]}
    alt = {cap.key(t):t for t in original["alternative"]}
    accounts = {}
    for arm in chart.ARMS:
        full = [a for a in original["tickets"] if a["event"].startswith(arm+"/")]
        accounts[arm] = {}
        for label,group in cc.groups(full):
            before = value(group,alt,market,grid)
            ref = original["accounts"][arm][label]
            assert all(ref[key]==val for key,val in before.items())
            kept = [a for a in group if not marked[a["event"]]["skip"]]
            dropped = [a for a in group if marked[a["event"]]["skip"]]
            assert len(kept)+len(dropped)==len(group)
            after = value(kept,alt,market,grid)
            delta = rc.delta(before,after,set())
            accounts[arm][label] = dict(before=before,after=after,
                                        vetoed=value(dropped,alt,market,grid),impact=delta)
        print(name,arm,[(label,v["vetoed"]["candidates"],round(v["after"]["end"],2),
                         round(v["impact"]["delta"],2)) for label,v in accounts[arm].items()],flush=True)
    return dict(decisions=marked,accounts=accounts,warmup=first,cold_differences=differences)


def warmup():
    """Read pre-window bars from the pinned Mac desk environment, without execution libraries."""
    signals = p.archive(cf.BASE/"okx26-chart-monday.json.gz",cm.FEED)
    result = {}
    for name in x.WINDOWS:
        plans = [t for b in signals["batches"] if b["period"]==name for t in b["rows"] if "levels" in t]
        result[name] = opening(signals,name,plans)
    print(json.dumps(result,allow_nan=False))


def main(root):
    import nautilus_trader
    out = root/"okx26-opposing-cloud.json.gz"
    if out.exists():
        raise FileExistsError(out)
    signals = p.archive(cf.BASE/"okx26-chart-monday.json.gz",cm.FEED)
    ledger = p.archive(cf.BASE/"okx26-chart-monday-capital.json.gz",cf.CAPITAL)
    history = p.archive(WATCHES,TRACE)
    assert history["inputs"][0]==ledger["engine"]["inputs"][0]==cm.FEED
    _,_,rolling,_,_,fees = rc.load()
    versions = [platform.python_version(),np.__version__,pd.__version__,nautilus_trader.__version__]
    assert ledger["engine"]["versions"]==versions
    assert ledger["risk"]==[c.CAPITAL,c.SLOTS,c.RISK,c.CAP] and ledger["costs"]==[c.MAKER,c.TAKER,c.SLIP]
    assert ledger["engine"]["sources"]["capital.py"]==o.sha(Path(c.__file__))
    result = dict(versions=versions,inputs=[cf.CAPITAL,cm.FEED,TRACE],windows=x.WINDOWS,periods={},
                  risk=ledger["risk"],costs=ledger["costs"])
    initial = json.loads(subprocess.check_output([o.ROOT/".venv/bin/python","-m",
        "yoyo.research_workspace.spike_goal.opposing_cloud","--warmup"],cwd=o.ROOT))
    for name in x.WINDOWS:
        plans = [t for b in signals["batches"] if b["period"]==name for t in b["rows"] if "levels" in t]
        result["periods"][name] = period(name,ledger["periods"][name],plans,
                                         contexts(history["batches"],name),fees,rolling,initial[name])
    def shared(name):
        rows = result["periods"][name]["decisions"]
        return {t["event"]:rows[t["event"]] for b in signals["batches"] if b["period"]==name
                for t in b["rows"] if "levels" in t and u.START<=t["t"]<u.SPLIT}
    assert shared("primary")==shared("recent")
    result.update(shared=len(shared("primary")))
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__ == "__main__":
    if sys.argv[1]=="--warmup":
        warmup()
    else:
        main(Path(sys.argv[1]))
