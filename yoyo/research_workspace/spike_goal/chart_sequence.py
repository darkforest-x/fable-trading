"""Check the ETH-style native 15m sequence using two already settled ledgers.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.chart_sequence <directory>
The conditioning event is a strictly earlier, eligible signal. Neither
M1-C payment, M2-A future outcome nor availability of a funded slot is an input.
"""
from collections import Counter
from pathlib import Path
import sys

from . import capital as c
from . import chart_leaders as lr
from . import confirmation_capital as cc
from . import demand_ablation as d
from . import depth_capital as dc
from . import four_warning as fw
from . import lower_paid as lp
from . import observe as o
from . import opposing_cloud as fv
from . import peers as p
from . import radar_capital as cap
from . import recent_capital as uc
from . import reclaim as x


def pair(rows):
    latest,links = {},{}
    for r in sorted(rows,key=lambda t:(t["t"],t["arm"]!="V3",t["event"])):
        key = r["week"],r["symbol"]
        if r["arm"]=="V4.2" and r["model"]=="M1-C" and r["swept"]:
            if "levels" in r:
                assert r["entry_time"]==r["t"]+o.FIVE
                latest[key] = r
        elif r["arm"]=="V3" and r["model"]=="M2-A" and "levels" in r:
            other = latest.get(key)
            if other is not None and other["entry_time"]<=r["t"]:
                assert r["event"] not in links and other["t"]<r["t"]
                links[r["event"]] = other["event"]
    return links


def payouts(t):
    legs = sorted(t["legs"],key=lambda l:l["key"].rsplit("/",1)[1])
    assert len(legs)==2
    return [l["exit_time"] if l["reason"]==4 else None for l in legs]


def account(items,alt,market,grid):
    result = {}
    for label,group in cc.groups(items):
        if label=="matched":
            paired = {t["event"] for t in group}
        if label.startswith("random"):
            assert paired=={t["event"] for t in group}
        now = fv.value(group,alt,market,grid)
        pays = [payouts(t) for t in group]
        result[label] = dict(now,first=sum(a is not None for a,b in pays),final=sum(b is not None for a,b in pays),
                             attribution=fw.attribution(now,group,grid))
    return result


def monday(symbol,start):
    frame,digest = c.bars(symbol,start,start+p.DAY)
    session = frame.iloc[-288:]
    assert session.index[0].value//1000000==start+o.FIVE
    return dict(high=float(session.high.max()),low=float(session.low.min()),source=digest)


def status(reference,key):
    actual = {r["event"]:r for r in reference["accepted"]}
    if key in actual:
        return dict(admitted=True,net=actual[key]["net"])
    return dict(admitted=False,reason=dict(reference["skips"])[key])


def inspect(name,feed,book,refs,fees,rolling):
    batches = [b for b in feed["batches"] if b["period"]==name]
    rows = [r for b in batches for r in b["rows"] if "levels" in r]
    starts = {b["week"]:b["start"] for b in batches}
    by_id = {r["event"]:r for r in rows}
    links = pair(rows)
    for k,v in links.items():
        assert pair([r for r in rows if r["t"]<=by_id[k]["t"]])[k]==v
    market,grid = (uc.marks(book,rolling) if name=="recent" else
                   dc.market_for(name,book["instruments"],fees))
    alt = {cap.key(t):t for t in book["alternative"]}
    base = [t for t in book["tickets"] if t["event"].startswith("V3/") and t["model"]=="M2-A"]
    selected = [t for t in base if t["event"] in links]
    full = account(base,alt,market,grid)
    chosen = account(selected,alt,market,grid)
    actual = {t["event"]:t for t in book["tickets"] if not t["draw"]}
    assert set(links)=={t["event"] for t in selected if not t["draw"]}
    cases = []
    for key,prior in links.items():
        a,b = by_id[prior],by_id[key]
        week = monday(b["symbol"],starts[b["week"]])
        assert abs(b["mid"]-(week["high"]+week["low"])/2)<1e-10
        assert b["target"]>=week["high"] and b["side"]==a["side"]==1
        def detail(r):
            k = r["event"]
            return dict(event=k,trigger=r["t"],quote=r["entry_time"],price=r["entry"],levels=r["levels"],
                        payments=payouts(actual[k]),net_r=actual[k]["net_r"],
                        original=status(refs[r["arm"]]["account"],k))
        cases.append(dict(symbol=b["symbol"],week=b["week"],monday=week,first=detail(a),second=detail(b)))
    print(name,"pairs",len(cases),"weeks",len({r["week"] for r in cases}),
          "symbols",Counter(r["symbol"] for r in cases),flush=True)
    for label,group in (("base",full),("required",chosen)):
        print(label,[(g["candidates"],g["trades"],round(g["end"],2),round(g["max_dd"]*100,2),
                     g["first"],g["final"]) for g in group.values()],flush=True)
    return dict(base=full,required=chosen,cases=cases)


def main(root):
    out = root/"okx26-chart-sequence.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,_,books,fees,rolling = d.load()
    feed = p.archive(Path("experiments/active/exp-spike-chart-demand-okx26-20261219-v1/okx26-chart-demand.json.gz"),lp.QUARTER)
    ref = p.archive(lr.WARNING,lr.DIGEST)
    result["inputs"].extend([lp.QUARTER,lr.DIGEST])
    for name in x.WINDOWS:
        result["periods"][name] = inspect(name,feed,books["15m"][name],ref["periods"][name]["all"],fees,rolling)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
