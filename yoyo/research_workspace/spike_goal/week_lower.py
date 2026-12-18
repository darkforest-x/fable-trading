"""Read the lower Monday extension from the first executable V3 observation only.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.week_lower <directory>
A source row is frozen at the signal close. Reconcile its next quote and
native receipt separately from selecting a row based on the sweep tag.
"""
from pathlib import Path
import sys

from . import capital as c
from . import confirmation_capital as cc
from . import lower_paid as lp
from . import observe as o
from . import peers as p
from . import radar_capital as cap
from . import reclaim as x
from . import week_confirm as study
from . import week_first as first
from . import week_five as wf


def sources(result):
    feeds = [
        (wf.cf.BASE/"okx26-chart-monday.json.gz",wf.cm.FEED),
        (wf.mk.BASE/"okx26-chart-btc.json.gz",wf.bc.FEED),
        (first.INPUT.with_name("okx26-week-five.json.gz"),first.SIGNALS)]
    result["inputs"].extend([sha for _,sha in feeds])
    result["sources"].update({q.name:o.sha(q) for q in map(Path,[__file__,lp.__file__,wf.__file__])})
    base,btc,direct = [p.archive(path,sha) for path,sha in feeds]
    assert direct["inputs"][1:]==[wf.cm.FEED,wf.bc.FEED]
    return base["batches"]+btc["batches"],direct["batches"]


def select(name,feeds,picks):
    """The chosen source is fixed by time and priority, never by a later tag."""
    rows = {}
    for j,batches in enumerate(feeds):
        for b in batches:
            if b["period"]!=name:
                continue
            for r in b["rows"]:
                event = r["event"]
                if r["model"]!="M1-C" or picks.get(event)!=j:
                    continue
                assert r["arm"]=="V3" and r["side"]==1 and event not in rows
                assert type(r["swept"]) is bool and r["origin"]<r["t"] and r["plan_time"]<=r["t"]
                assert r["t"]+o.FIVE==r["entry_time"] and r["levels"][1:]==[r["mid"],r["target"]]
                rows[event] = r
    return rows


def reconcile(items,rows,market,grid):
    tagged = lp.classified(rows,items)
    for t in items:
        if t["draw"]:
            continue
        r = rows[t["event"]]
        assert r["score"]==t["score"] and r["symbol"]==t["symbol"]
        assert r["entry"]==t["price"] and r["entry_time"]==grid[t["i"]]
        assert r["t"]==grid[t["i"]-1] and r["close"]==market[t["symbol"]][0][t["i"]-1]
    return tagged


def evaluate(name,book,ref,market,grid,rows):
    sub = {k:[t for t in book[k] if t["event"] in rows] for k in ("tickets","alternative")}
    alt = {cap.key(t):t for t in sub["alternative"]}
    summary = study.measure(name,sub,market,grid,ref)
    paid = lp.value(rows,sub["tickets"],market,grid,alt)
    for label,account in paid["accounts"].items():
        current = summary["accounts"][label]
        assert all(current[k]==v for k,v in account.items() if k not in ("paid","by_asset"))
        current["paid"] = account["paid"]
    return dict(summary,payments=paid["payments"],weekly_pair_deltas=paid["weeks"])


def opening(name,base,direct,earlier,fees,rolling,feeds):
    ref = earlier[name]
    _,book,market,grid = study.opening(name,base[name],direct[name],ref,fees,rolling)
    rows = select(name,feeds,ref["picks"])
    items = [t for t in book["tickets"] if t["model"]=="M1-C"]
    tagged = reconcile(items,rows,market,grid)
    return book,market,grid,rows,{k:r for k,r in rows.items() if k in tagged}


def main(root):
    out = root/"okx26-week-lower.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,base,direct,earlier,fees,rolling = study.load()
    feeds = sources(result)
    for name in x.WINDOWS:
        book,market,grid,rows,tags = opening(name,base,direct,earlier,fees,rolling,feeds)
        original = evaluate(name,book,earlier[name],market,grid,rows)
        lower = evaluate(name,book,original,market,grid,tags)
        result["periods"][name] = dict(base=original,lower=lower,tags=sorted(tags))
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
