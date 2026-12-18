"""Price the fixed local-four-omit candidate on earlier half-years with native receipts.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.early_history_capital <directory> <signal SHA> <rates SHA>
The source rows are fixed, all controls are redrawn on the earlier timestamps
with the original seed and eligibility, and each half-year restarts at 1,000.
"""
from pathlib import Path
import sys

import numpy as np

from . import capital as c
from . import chart_capacity as mk
from . import chart_pooled as cp
from . import confirmation_capital as cc
from . import early_history as h
from . import early_rates as rates
from . import expanded as e
from . import four_warning as fw
from . import local_boxes_capital as lb
from . import local_calendar as cal
from . import local_four_omit as omit
from . import local_four_stress as ref
from . import local_paired_costs as costs
from . import local_plus_four as mix
from . import observe as o
from . import opposing_cloud as fv
from . import peers as p
from . import radar_capital as cap


def validate():
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    result,local,four,_,_,_,_ = mix.load()
    reference = p.archive(ref.INPUT,ref.DIGEST)
    assert all(result[k]==reference[k] for k in ("risk","costs","versions"))
    left = p.archive(p.ROOT/"exp-spike-local-quarter-okx26-20261219-v1"/"okx26-local-quarter.json.gz",h.LOCAL)
    right = p.archive(p.ROOT/"exp-spike-four-retest-okx26-20261219-v1"/"okx26-four-retest.json.gz",h.fc.FEED)
    original,_ = lb.executable(dict(batches=[dict(b,rows=[r for r in b["rows"] if r["arm"]==arm])
                    for arm,source in ((cal.ARM,left),("V3",right)) for b in source["batches"]]))
    checks = {}
    for name in local:
        raw,_,aliases = mix.combine(local[name],four[name])
        assert not aliases
        drop = omit.omitted(raw)
        actual = {t["event"]:t for t in raw if t["event"] not in drop and not t["draw"]}
        assert len(actual)==reference["periods"][name]["groups"]["all"]["candidates"]
        plans = [r for b in original["batches"] if b["period"]==name for r in b["rows"] if h.candidate(r)]
        assert len(plans)==len(actual) and {r["event"] for r in plans}==actual.keys()
        for r in plans:
            t = actual[r["event"]]
            assert all(t[k]==r[k] for k in ("symbol","model","score","side"))
            assert t["price"]==r["entry"] and t["time"]==r["entry_time"]==r["t"]+o.FIVE
            assert r["expires"]-r["entry_time"]==(t["end_i"]-t["i"])*o.FIVE
            digits = 10 if r["symbol"]=="PEPE-USDT-SWAP" else 7
            assert [t["stop"],*t["targets"]]==[round(v*r["entry"]/r["entry"],digits) for v in r["levels"]]
        checks[name] = len(plans)
    result.update(verified_baseline=checks,seed=20261219,windows=h.WINDOWS)
    result["inputs"].extend([ref.DIGEST,h.LOCAL,h.fc.FEED])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,h.__file__,nt.__file__,
                             rates.__file__,cap.__file__,lb.__file__,costs.__file__,fw.__file__])})
    return result


def market_for(name,book,fees):
    start,end = h.WINDOWS[name]
    grid = np.arange(start-288*o.FIVE,end+o.FIVE,o.FIVE)
    market = {}
    for s,meta in book["instruments"].items():
        left = meta["start"]
        frame,digest = c.bars(s,left,end)
        offset = (left-start)//o.FIVE
        assert digest==meta["ohlc_sha256"] and np.array_equal(frame.index.as_unit("ms").asi8,grid[offset:])
        rate = e.rates_for(fees[s]["ticks"],grid[offset:])
        market[s] = tuple(np.pad(v,(offset,0),constant_values=np.nan) for v in (frame.close.values,rate))
    return market,grid


def monthly(name,account,tickets,market,grid):
    check = c.allocate(tickets,market,grid,sample_at=slice(None))
    curve = check.pop("sampled_equity")
    assert all(account[k]==check[k] for k in check)
    segments = [cal.segment(grid,curve,a,b) for a,b in cal.months(*h.WINDOWS[name])]
    assert len(segments)==6 and abs(c.CAPITAL+sum(r["change"] for r in segments)-account["end"])<1e-6
    return segments


def measure(name,book,fees):
    market,grid = market_for(name,book,fees)
    assert not cp.representatives(book["tickets"])
    alt = {cap.key(t):t for t in book["alternative"]}
    groups = dict(cc.groups(book["tickets"]))
    accounts = {}
    for label,items in groups.items():
        v = fv.value(items,alt,market,grid)
        paths = {t["event"]:mk.fractions(t,market,grid) for t in items}
        upper = mk.compute(items,paths)
        assert len(paths)==len(items) and v["highest"]<=upper["peak"]+1e-6 and v["end"]<=upper["end"]+1e-6
        months = monthly(name,v,items,market,grid)
        accounts[label] = dict(v,bound=upper,monthly=months,source=cp.breakdown(v),
                               attribution=fw.attribution(v,items,grid))
    paired = costs.pairs(groups,{t["event"] for t in groups["matched"]})
    a = accounts["all"]
    print(name,a["candidates"],a["trades"],a["win"],round(a["max_dd"]*100,2),
          [round(v["end"],2) for v in accounts.values()],round(a["bound"]["peak"],2),flush=True)
    book.update(accounts=accounts,paired=paired)


def main(root,signal_sha,rates_sha):
    out = root/"okx26-early-history-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    feed = p.archive(root/"okx26-early-history.json.gz",signal_sha)
    archive = p.archive(root/"okx26-early-rates.json.gz",rates_sha)
    assert feed["inputs"]==[h.LOCAL,h.fc.FEED,ref.DIGEST] and archive["input"]==p.INPUTS["reviews"]
    assert {k:tuple(v) for k,v in feed["windows"].items()}==h.WINDOWS
    assert archive["spans"].keys()==archive["funding"].keys()
    for s,span in archive["spans"].items():
        ticks = archive["funding"][s]["ticks"]
        assert ticks==rates.checked(dict(ticks),*span)
    result = validate()
    data,excluded = lb.executable(feed)
    data["batches"] = [dict(b,rows=[r for r in b["rows"] if h.candidate(r)]) for b in data["batches"]]
    result["inputs"].extend([signal_sha,rates_sha])
    result.update(excluded=excluded)
    engine = {k:v for k,v in result.items() if k!="periods"}
    caches = []
    for name in h.WINDOWS:
        book,used = cap.period(name,data,archive["funding"],root,engine,arms=(),windows=h.WINDOWS,
                               tradables=feed["symbols"])
        caches.extend(used)
        measure(name,book,archive["funding"])
        result["periods"][name] = book
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for cache in caches:
        cache.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2],sys.argv[3])
