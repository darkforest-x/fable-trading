"""Measure the NY Monday calendar change using existing and supplemental Nautilus fills.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.chart_monday_capital <directory>
Keep V3 untouched and replace a Tuesday order only if the native event was seen
on Monday. Overlapping histories with different contractual deadlines never share fills.
"""
from pathlib import Path
import platform
import sys

import numpy as np
import pandas as pd

from . import capital as c
from . import chart_monday as cm
from . import chart_quarter as chart
from . import chart_quarter_capital as cq
from . import depth_capital as dc
from . import monday_reclaim as m
from . import monday_reclaim_capital as mc
from . import observe as o
from . import peers as p
from . import radar_capital as cap
from . import recent as u
from . import recent_capital as uc
from . import reclaim as x
from . import reclaim_capital as rc

FEED = "d8825da6d0097471c201141e3e6e1b4a1190ea430e3f081691dfd0d2a5741d1b"
ORIGINAL = "00f02ed7eae61685088f56101e9bfbb355b9c45c7522a76a7eb9998687f0c7a7"
RECOVERY = "f8b38b44ec5882f60153a6647cd70a8cd09d103f65d45e1fc7c8c33b6faabf91"


def stitch(old, extra, change):
    remove = set(change["remove"])
    keep = dict(instruments=old["instruments"])
    for key in ("tickets","alternative"):
        keep[key] = [t for t in old[key] if t["event"] not in remove]
    assert sum(not t["draw"] for t in keep["tickets"]) == change["retained"]
    assert sorted(t["event"] for t in extra["tickets"] if not t["draw"]) == change["add"]
    return mc.joined(keep,extra)


def portable(earlier, events, extended):
    valid = {t["event"]:t for t in earlier["tickets"] if not t["draw"] and
             t["time"] >= u.START+o.FIVE and t["event"] not in extended}
    return valid, [t for t in events if t["event"] not in extended]

def peak_bound(tickets, market, grid, terminal):
    """Bound a subset's equity at every 5m close, even if it later gives back profits.

    The occupied-slot terminal bound already credits every positive final contribution
    of any chosen prefix. Excess open profit over that credit is at most admission
    equity times the solo positive excess fraction. For any history's peak P, every
    admission uses at most P. Hence P <= terminal + P * max_clock(sum of top two
    live excess fractions). Duplicate symbols may inflate this diagnostic only.
    """
    assert c.SLOTS == 2
    first, second = np.zeros(len(grid)), np.zeros(len(grid))
    for t in tickets:
        s,i,j = t["symbol"],t["i"],t["last"]
        section = slice(i,j+1)
        window = {s:tuple(array[section] for array in market[s])}
        solo = c.allocate([rc.e.align(t,-i)],window,grid[section],sample_at=slice(None))
        assert abs(solo["end"]/c.CAPITAL-1-min(c.RISK,c.CAP*t["risk"]/t["price"])*t["net_r"]) < 1e-10
        excess = np.maximum(0.,(solo["sampled_equity"]-max(solo["end"],c.CAPITAL))/c.CAPITAL)+1e-12
        second[section] = np.maximum(second[section],np.minimum(first[section],excess))
        first[section] = np.maximum(first[section],excess)
    at = int(np.argmax(first+second))
    delta = float(first[at]+second[at])
    assert 0 <= delta < 1
    return dict(at=int(grid[at]), excess=delta, upper=terminal/(1-delta))


def full_account(name, book, old, reference, rows, changes, prices, rolling):
    market, grid = (uc.marks(book,rolling) if name=="recent" else
                    dc.market_for(name,book["instruments"],prices))
    assert {t["event"] for t in book["tickets"] if not t["draw"]} == {r["event"] for r in rows}
    alternatives = {cap.key(t):t for t in book["alternative"]}
    adds = set(changes["add"])
    accounts, impact = {}, {}
    for arm in chart.ARMS:
        before = old["accounts"][arm]
        group = [t for t in book["tickets"] if t["event"].startswith(arm+"/")]
        if arm=="V3":
            assert group == [t for t in old["tickets"] if t["event"].startswith(arm+"/")]
            accounts[arm] = before
        else:
            accounts[arm] = cap.evaluate(group,alternatives,market,grid)
        impact[arm] = {k:rc.delta(before[k],a,adds) for k,a in accounts[arm].items()}
    book.update(accounts=accounts, impact=impact)
    book.update(cq.audit(name,book,reference,rows,prices,rolling))
    peaks = {}
    for label,group in rc.cc.groups(book["tickets"]):
        ceiling = book["ceilings"][label]
        peaks[label] = peak_bound(group,market,grid,ceiling["upper"])
        for arm in chart.ARMS:
            members = [t for t in group if t["event"].startswith(arm+"/")]
            actual = c.allocate(members,market,grid,sample_at=slice(None))
            marks = actual.pop("sampled_equity")
            entry = accounts[arm][label]
            assert all(v==entry[k] for k,v in actual.items())
            high = int(marks.argmax())
            entry.update(highest=float(marks[high]),highest_time=int(grid[high]))
            assert entry["highest"] <= peaks[label]["upper"]
    book["peaks"] = peaks
    print(name, "bounds by mark", {k:round(v["upper"],2) for k,v in peaks.items()},flush=True)
    print(name, "accounts", {arm:round(a["all"]["end"],2) for arm,a in accounts.items()},flush=True)


def main(root):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    import nautilus_trader
    out = root/"okx26-chart-monday-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    feed = p.archive(root/"okx26-chart-monday.json.gz",FEED)
    base = p.archive(cm.BASE/"okx26-chart-quarter-capital.json.gz",ORIGINAL)
    monday = p.archive(cm.MONDAY/"okx26-monday-reclaim-capital.json.gz",RECOVERY)
    previous = p.archive(m.BASE/"okx26-reclaim-capital.json.gz",m.PRIOR)
    _,_,rolling,_,_,fees = rc.load()
    new = mc.incremental(feed)
    versions = [platform.python_version(),np.__version__,pd.__version__,nautilus_trader.__version__]
    engine = dict(versions=versions,inputs=[FEED,ORIGINAL,RECOVERY,*base["engine"]["inputs"]],
                  sources={q.name:o.sha(q) for q in map(Path,[__file__,nt.__file__,c.__file__,cap.__file__,
                                                              cq.__file__,rc.oc.__file__,uc.__file__,mc.__file__])})
    for data in (base,monday,previous):
        assert versions == data["engine"]["versions"]
        assert data["risk"] == [c.CAPITAL,c.SLOTS,c.RISK,c.CAP] and data["costs"] == [c.MAKER,c.TAKER,c.SLIP]
        assert data["engine"]["sources"]["nautilus_independent.py"] == engine["sources"]["nautilus_independent.py"]
    result = dict(engine=engine,costs=base["costs"],risk=base["risk"],periods={},seed=20261219)
    caches = []
    for name in x.WINDOWS:
        old = base["periods"][name]
        recovered = monday["periods"][name]["increment"]
        reference = mc.joined(previous["periods"][name],recovered)
        prices = rolling["funding"] if name=="recent" else fees
        shared = None
        if name=="recent":
            earlier = result["periods"]["primary"]["increment"]
            events = [t for b in new["batches"] if b["period"]==name for t in b["rows"]]
            first,common = portable(earlier,events,set(feed["extended"]))
            shared = uc.reuse_shared(earlier,rolling,first,common)
        extra, used = cap.period(name,new,prices,root,engine,arms=chart.ARMS[1:],reuse=cq.reuse(recovered,shared),
                                 windows=x.WINDOWS,partial=True)
        caches.extend(used)
        change = feed["changes"][name]
        book = stitch(old,extra,change)
        rows = [r for b in feed["batches"] if b["period"]==name for r in b["rows"] if "levels" in r]
        full_account(name,book,old,reference,rows,change,prices,rolling)
        result["periods"][name] = dict(book,increment=extra,window=x.WINDOWS[name])
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for cache in caches:
        cache.unlink()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
