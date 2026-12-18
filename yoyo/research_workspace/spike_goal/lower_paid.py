"""Test the native lower sweep tag only within eligible M1-C parents.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.lower_paid <directory> <five sha> <five capital sha>
Read both SHA-256 values from the registered structure-five artifacts. All
signals are post-confirmation. The denominator is not every 1.618 touch.
"""
from collections import defaultdict
from pathlib import Path
import sys

from . import capital as c
from . import chart_quarter as chart
from . import confirmation_capital as cc
from . import demand_ablation as d
from . import depth_capital as dc
from . import four_warning as fw
from . import observe as o
from . import opposing_cloud as fv
from . import peers as p
from . import radar_capital as cap
from . import recent_capital as uc
from . import reclaim as x

FOUR = "d12f82d45087d0858a4e82143b0ec1748665ea39a7dee7549f0d094e94a3f655"
QUARTER = "6139c6fa3d76fca2bfec01cea1afd53f4dd197c8eb41bd35236553efdebd68c3"
FIVE = p.ROOT/"exp-spike-structure-five-okx26-20261219-v1"


def classified(rows,items):
    parents = {t["event"]:t for t in items if not t["draw"]}
    assert len(parents)==sum(not t["draw"] for t in items)
    assert set(parents)==set(rows)
    for k,r in rows.items():
        assert r["model"]==parents[k]["model"]=="M1-C" and r["side"]==1
        assert r["t"]+o.FIVE==parents[k]["time"] and type(r["swept"]) is bool
    return {k for k,r in rows.items() if r["swept"]}


def paired_weeks(rows,group):
    """Pair real minus mean control payouts in each originating NY week."""
    totals = defaultdict(lambda:[0,0.,0.,0.])
    by_parent = defaultdict(dict)
    for t in group:
        if t["matches"]==2:
            by_parent[t["event"]][t["draw"]] = t
    for k,draws in by_parent.items():
        assert set(draws)=={0,1,2}
        diff = totals[rows[k]["week"]]
        diff[0] += 1
        for i,t in draws.items():
            weight = 1 if i==0 else -.5
            reasons = {l["key"].rsplit("/",1)[1]:l["reason"] for l in t["legs"]}
            diff[1] += weight*(reasons["0"]==4)
            diff[2] += weight*(reasons["1"]==4)
            diff[3] += weight*t["net_r"]
    return dict(totals)


def value(rows,items,market,grid,alt):
    payments = cc.targets(items)
    weeks = paired_weeks(rows,items)
    assert sum(v[0] for v in weeks.values())==payments["matched"]["n"]
    for i,field in enumerate(("midpoint","opposite","net_r"),1):
        delta = payments["matched"][field]-.5*(payments["random1"][field]+payments["random2"][field])
        assert abs(sum(v[i] for v in weeks.values())-delta)<1e-8
    accounts = {}
    for label,group in cc.groups(items):
        account = fv.value(group,alt,market,grid)
        accepted = {t["event"] for t in account["accepted"]}
        placed = [dict(t,draw=0) for t in group if t["event"] in accepted]
        paid = cc.targets(placed)["all"]
        assert paid["n"]==account["trades"]
        accounts[label] = dict(account,paid=paid,by_asset=fw.attribution(account,group,grid)["symbol"])
    return dict(payments=payments,weeks=weeks,accounts=accounts)


def period(name,feed,book,arms,fees,rolling):
    market,grid = (uc.marks(book,rolling) if name=="recent" else
                   dc.market_for(name,book["instruments"],fees))
    alt = {cap.key(t):t for t in book["alternative"]}
    result = {}
    for arm in arms:
        rows = {r["event"]:r for b in feed["batches"] if b["period"]==name for r in b["rows"]
                if r["arm"]==arm and "levels" in r and r["model"]=="M1-C"}
        items = [t for t in book["tickets"] if t["model"]=="M1-C" and t["event"].startswith(arm+"/")]
        tags = classified(rows,items)
        tagged = [t for t in items if t["event"] in tags]
        base = value(rows,items,market,grid,alt)
        only = value(rows,tagged,market,grid,alt)
        result[arm] = dict(base=base,tagged=only)
        if "extension" in book:
            assert book["extension"][arm]==only["payments"]
        print(name,arm,round(base["accounts"]["all"]["end"],2),
              [round(v["end"],2) for v in only["accounts"].values()],
              [(p["n"],p["midpoint"],p["opposite"]) for p in only["payments"].values()],flush=True)
    return result


def main(root,digest,ledger):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    out = root/"okx26-lower-paid.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,_,books,fees,rolling = d.load()
    feeds = {"4H":p.archive(Path("experiments/active/exp-spike-four-demand-okx26-20261219-v1/okx26-four-demand.json.gz"),FOUR),
             "15m":p.archive(Path("experiments/active/exp-spike-chart-demand-okx26-20261219-v1/okx26-chart-demand.json.gz"),QUARTER),
             "5m":p.archive(FIVE/"okx26-structure-five.json.gz",digest)}
    five = p.archive(FIVE/"okx26-structure-five-capital.json.gz",ledger)
    assert five["engine"]["inputs"][0]==digest and five["engine"]["versions"]==result["versions"]
    assert five["engine"]["sources"]["nautilus_independent.py"]==o.sha(Path(nt.__file__))
    assert all(result[k]==five[k] for k in ("risk","costs"))
    books["5m"] = five["periods"]
    result["inputs"] += [FOUR,QUARTER,digest,ledger]
    for clock,feed in feeds.items():
        print(clock,flush=True)
        arms = chart.ARMS[1:] if clock=="5m" else chart.ARMS
        for name in x.WINDOWS:
            data = period(name,feed,books[clock][name],arms,fees,rolling)
            result["periods"].setdefault(name,{})[clock] = data
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2],sys.argv[3])
