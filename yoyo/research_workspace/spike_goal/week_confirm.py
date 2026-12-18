"""Confirm two weekly V3 chart observations only when both are executable.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.week_confirm <directory>
The selected order is submitted on the second clock's next quote, including
that order's own levels, expiry, score and original pair of matched controls.
"""
from collections import Counter
from pathlib import Path
import sys

from . import capital as c
from . import chart_capacity as mk
from . import confirmation_capital as cc
from . import demand_ablation as d
from . import depth_capital as dc
from . import four_warning as fw
from . import local_calendar as cal
from . import local_paired_costs as costs
from . import observe as o
from . import opposing_cloud as fv
from . import peers as p
from . import radar_capital as cap
from . import recent_capital as uc
from . import reclaim as x
from . import week_first as first

BASE = p.ROOT/"exp-spike-week-first-okx26-20261219-v1"/"okx26-week-first.json.gz"
PRIOR = "5f34321bc07a09ba5af54142d3c61a27c57ae4d5b00d6308065771e4c9412b4f"
DIRECT = "0a80810a546149524c13425350884f2a8bfcea967290b71a553603f35949bfdb"


def confirmed(rows):
    sources = [{first.key(t):t for t in items if not t["draw"]} for items in rows]
    assert all(len(s)==sum(not t["draw"] for t in items) for s,items in zip(sources,rows))
    records = {}
    for k in sorted(sources[0].keys()&sources[1].keys()):
        a,b = [s[k] for s in sources]
        assert a["side"]==b["side"]
        j = int(b["time"]>a["time"])
        late,early = (b,a) if j else (a,b)
        ready = late["time"]-o.FIVE
        assert late["event"] not in records
        assert late["time"]==early["time"] or early["time"]<=ready
        records[late["event"]] = dict(source=j,time=late["time"],decision=ready,first=early["event"],
                                      lag=late["time"]-early["time"])
    return records


def load():
    result,_,books,fees,rolling = d.load()
    direct = p.archive(first.INPUT,DIRECT)
    earlier = p.archive(BASE,PRIOR)
    assert first.SIGNALS in direct["inputs"] and DIRECT in earlier["inputs"]
    assert all(direct[k]==earlier[k]==result[k] for k in ("risk","versions","costs"))
    result["inputs"].extend([DIRECT,PRIOR])
    result["sources"] = {q.name:o.sha(q) for q in map(Path,[__file__,c.__file__,fv.__file__,first.__file__,
                         cc.__file__,d.__file__,mk.__file__,cal.__file__,costs.__file__,fw.__file__])}
    return result,books["15m"],direct["periods"],earlier["periods"],fees,rolling


def opening(name,base,direct,reference,fees,rolling):
    rows,book,picks,kinds = first.assemble(base,direct)
    assert reference["picks"]==picks and reference["kinds"]==kinds
    instruments = dict(base["instruments"])
    for s,meta in direct["instruments"].items():
        assert instruments.setdefault(s,meta)["ohlc_sha256"]==meta["ohlc_sha256"]
    market,grid = (uc.marks(dict(instruments=instruments),rolling) if name=="recent" else
                   dc.market_for(name,instruments,fees))
    alt = {cap.key(t):t for t in book["alternative"]}
    for label,items in cc.groups(book["tickets"]):
        a = fv.value(items,alt,market,grid)
        assert all(a[k]==reference["accounts"][label][k] for k in a)
    return rows,book,market,grid


def measure(name,book,market,grid,reference):
    alt = {cap.key(t):t for t in book["alternative"]}
    groups = dict(cc.groups(book["tickets"]))
    accounts = {}
    for label,items in groups.items():
        prior = reference["accounts"][label]
        account = fv.value(items,alt,market,grid)
        paths = {t["event"]:mk.fractions(t,market,grid) for t in items}
        bound = mk.compute(items,paths)
        assert len(paths)==len(items) and account["highest"]<=bound["peak"]+1e-6
        assert account["end"]<=bound["end"]+1e-6
        accounts[label] = dict(account,bound=bound,attribution=fw.attribution(account,items,grid),
                               calendar=cal.split(name,items,market,grid,account),prior_end=prior["end"],
                               prior_max_dd=prior["max_dd"])
    paired = paired_sample(groups)
    a = accounts["all"]
    print(name,a["candidates"],a["trades"],a["win"],round(a["max_dd"]*100,2),
          [round(v["end"],2) for v in accounts.values()],round(a["bound"]["peak"],2),flush=True)
    return dict(accounts=accounts,paired=paired)


def paired_sample(groups):
    """No paired evidence when a prospective gate admits no matched signals."""
    if not groups["matched"]:
        assert not groups["random1"] and not groups["random2"]
        return None
    return costs.pairs(groups,{t["event"] for t in groups["matched"]})


def main(root):
    out = root/"okx26-week-confirm.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,base,direct,earlier,fees,rolling = load()
    for name in x.WINDOWS:
        reference = earlier[name]
        rows,_,market,grid = opening(name,base[name],direct[name],reference,fees,rolling)
        plans = confirmed(rows)
        clocks = Counter("tie" if not a["lag"] else ("first15" if a["source"] else "first5")
                         for a in plans.values())
        assert all(clocks[k]==reference["counts"].get(k,0) for k in ("first15","first5","tie"))
        book = {k:[t for j,v in enumerate((base[name],direct[name])) for t in v[k]
                   if t["event"] in plans and plans[t["event"]]["source"]==j]
                for k in ("tickets","alternative")}
        actual = [t for t in book["tickets"] if not t["draw"]]
        assert len(actual)==len(plans) and all(t["time"]==plans[t["event"]]["time"] for t in actual)
        value = measure(name,book,market,grid,reference)
        result["periods"][name] = dict(value,confirmed=plans,clocks=dict(clocks))
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
