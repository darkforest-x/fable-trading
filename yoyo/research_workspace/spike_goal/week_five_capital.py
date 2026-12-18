"""Value standalone direct M5 V3 plans on the same calendar as the verified M15 comparator.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.week_five_capital <directory> <feed digest>
No orders from other clocks enter this account. All reused economic contracts
retain the current observation's priority, not the donor's rank.
"""
from collections import Counter
from pathlib import Path
import sys

from . import capital as c
from . import chart_capacity as mk
from . import chart_leaders as lr
from . import chart_warning as w
from . import confirmation_capital as cc
from . import demand_ablation as d
from . import depth_capital as dc
from . import four_hour_capital as h
from . import four_warning as fw
from . import local_boxes_capital as lb
from . import local_calendar as cal
from . import local_lower as ll
from . import local_paired_costs as costs
from . import observe as o
from . import opposing_cloud as fv
from . import peers as p
from . import radar_capital as cap
from . import recent_capital as uc
from . import reclaim as x
from . import reclaim_capital as rc
from . import week_five as wf


def overlap(direct,prior):
    """Compare origin identity and economic terms without suppressing an earlier observation."""
    current,old = [{t["event"]:t for t in group if not t["draw"]} for group in (direct,prior)]
    keys = sorted(current.keys()&old.keys())
    timing = Counter()
    same = []
    for k in keys:
        a,b = current[k],old[k]
        assert all(a[v]==b[v] for v in ("symbol","side","model"))
        timing["earlier" if a["time"]<b["time"] else "later" if a["time"]>b["time"] else "equal"] += 1
        if cc.contract(a)==cc.contract(b):
            same.append(k)
    return dict(common=len(keys),before_only=len(old)-len(keys),direct_only=len(current)-len(keys),
                identical=same,timing=dict(timing))


def compare(name,book,base,reference,rows,fees,rolling):
    instruments = dict(base["instruments"])
    for symbol,meta in book["instruments"].items():
        assert instruments.setdefault(symbol,meta)["ohlc_sha256"]==meta["ohlc_sha256"]
    market,grid = (uc.marks(dict(instruments=instruments),rolling) if name=="recent" else
                   dc.market_for(name,instruments,fees))
    past = w.eligible([t for t in base["tickets"] if t["event"].startswith("V3/")])
    old = dict(cc.groups(past))
    old_alt = {cap.key(t):t for t in base["alternative"]}
    alt = {cap.key(t):t for t in book["alternative"]}
    groups = dict(cc.groups(book["tickets"]))
    seen = {r["event"]:r for r in rows}
    assert len(seen)==len(rows)==len(groups["all"])
    assert all(r["arm"]=="V3" and r["model"]!="M2-D" for r in rows)
    for t in book["tickets"]+book["alternative"]:
        a = seen[t["event"]]
        assert all(t[k]==a[k] for k in ("score","side","model","symbol"))
        if not t["draw"]:
            assert t["time"]==a["entry_time"]==a["t"]+o.FIVE
    coverage = overlap(groups["all"],past)
    assert set(coverage["identical"])<=set(book["reused"])
    accounts = {}
    for label,items in groups.items():
        before = fv.value(old[label],old_alt,market,grid)
        assert before==reference[label]["V3"]["account"]
        actual = fv.value(items,alt,market,grid)
        paths = {t["event"]:mk.fractions(t,market,grid) for t in items}
        bound = mk.compute(items,paths)
        assert len(paths)==len(items) and actual["highest"]<=bound["peak"]+1e-6
        assert actual["end"]<=bound["end"]+1e-6
        accounts[label] = dict(actual,prior={k:before[k] for k in
            ("end","max_dd","highest","candidates","trades","win","components")},bound=bound,
            calendar=cal.split(name,items,market,grid,actual),attribution=fw.attribution(actual,items,grid))
    matched = {t["event"] for t in groups["matched"]}
    paid = {t["event"] for t in accounts["matched"]["accepted"]}
    book.update(accounts=accounts,coverage=coverage,paired=costs.pairs(groups,matched),
                funded_subset=costs.pairs(groups,paid),cash=costs.actual(groups,accounts))
    a = accounts["all"]
    print(name,a["candidates"],a["trades"],a["win"],round(a["max_dd"]*100,2),
          [round(v["end"],2) for v in accounts.values()],round(a["bound"]["peak"],2),flush=True)


def run(root,digest):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    out = root/"okx26-week-five-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    feed = p.archive(root/"okx26-week-five.json.gz",digest)
    assert feed["inputs"]==[wf.sc.FEED,wf.cm.FEED,wf.bc.FEED]
    data,excluded = lb.executable(feed)
    prior = p.archive(lr.WARNING,lr.DIGEST)
    result,_,books,fees,rolling = d.load()
    fixed = p.archive(lb.FIVE,lb.FIVE_LEDGER)
    _,local = ll.load_local("5m",result)
    assert result["versions"]==fixed["engine"]["versions"]==prior["versions"]
    assert fixed["engine"]["sources"]["nautilus_independent.py"]==o.sha(Path(nt.__file__))
    assert all(result[k]==fixed[k]==prior[k] for k in ("risk","costs"))
    result["inputs"].extend([digest,lr.DIGEST,lb.FIVE_LEDGER])
    engine = dict(versions=result["versions"],inputs=result["inputs"],
                  sources={q.name:o.sha(q) for q in map(Path,[__file__,c.__file__,nt.__file__,cap.__file__,
                     cc.__file__,lb.__file__,uc.__file__,h.__file__,rc.__file__,d.__file__,fv.__file__,
                     mk.__file__,cal.__file__,costs.__file__])})
    result.update(engine=engine,seed=20261219,excluded=excluded)
    caches = []
    for name in x.WINDOWS:
        rates,shared,common = fees,None,set()
        if name=="recent":
            rates = rolling["funding"]
            shared,common = h.rolling_reuse(result["periods"]["primary"],data,rolling,fees)
        previous = books["15m"][name]
        reuse = rc.actuals(previous,rc.actuals(fixed["periods"][name],rc.actuals(local["periods"][name],shared)))
        book,used = cap.period(name,data,rates,root,engine,arms=(),reuse=reuse,windows=x.WINDOWS,
                               partial=True,tradables=feed["symbols"])
        caches.extend(used)
        assert common<=set(book["reused"])
        rows = [r for b in data["batches"] if b["period"]==name for r in b["rows"]]
        compare(name,book,previous,prior["periods"][name],rows,fees,rolling)
        result["periods"][name] = book
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for cache in caches:
        cache.unlink()


if __name__=="__main__":
    run(Path(sys.argv[1]),sys.argv[2])
