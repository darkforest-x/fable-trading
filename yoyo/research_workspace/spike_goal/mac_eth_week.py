"""Historical influence of the ETH discovery week, including displaced orders.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_eth_week <directory>
Post hoc sensitivity only. Remove all children of the original ETH signal
clocks, never a random draw based on its reassigned time. Existing receipts
determine exits. The price landmark audit is descriptive and changes no order.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_goal_pace as pace
from . import mac_live_structure as live
from . import mac_quality as q
from . import mac_slow_charts as slow
from . import observe as o
from . import peers as p

INPUT = p.ROOT/"exp-spike-mac-live-structure-okx26-20261219-v1"/"okx26-mac-live-structure.json.gz"
DIGEST = "3bb725d28dc95ce369359e2593dbdd9248fef9464bdde54694783420814718e2"
SYMBOL = "ETH-USDT-SWAP"
WEEK = "2026-12-14"
ORDER = "Weekly/V3/ETH-USDT-SWAP/2026-12-14/M2-A/1797467400"


def omitted(items):
    return {t["event"] for t in items if not t["draw"] and t["symbol"]==SYMBOL
            and pace.week_window(t["time"]-o.FIVE)["week"]==WEEK}


def levels(frame,start,end,prices):
    """First 5m high and close after entry, through the final exit bar only."""
    clock = frame.index.as_unit("ms").asi8
    active = frame[(clock>start)&(clock<=end)]
    assert len(active)*o.FIVE==end-start
    def first(series):
        return int(series.index[0].value//1000000) if len(series) else None
    return {name:dict(price=price,high=first(active[active.high>=price]),close=first(active[active.close>=price]))
            for name,price in prices.items()}


def landmarks(result,book,ref):
    source = p.archive(chain.first.INPUT,chain.study.DIRECT)["periods"]["recent"]
    five = p.archive(chain.first.INPUT.with_name("okx26-week-five.json.gz"),chain.first.SIGNALS)
    path,sha = q.union.earlier.data.s.ll.FIXED["15m"]
    chart = p.archive(path,sha)
    result["inputs"].extend([chain.study.DIRECT,chain.first.SIGNALS,sha])
    parent, = ref["proof"][ORDER]["parents"]
    def get(feed,key):
        row, = [r for b in feed["batches"] if b["period"]=="recent" for r in b["rows"]
                if r["event"]==key.split("/",1)[1] and "levels" in r]
        return row
    trigger,setup = get(five,ORDER),get(chart,parent)
    orders = {t["event"]:t for t in book["tickets"] if not t["draw"]}
    t,watch = orders[ORDER],orders[parent]
    old, = [v for v in source["tickets"] if not v["draw"] and v["event"]==trigger["event"]]
    assert dict(old,event=ORDER)==t
    assert t["side"]==watch["side"]==1 and setup["swept"] and setup["model"]=="M1-C"
    assert watch["time"]==setup["entry_time"]<trigger["t"]==t["time"]-o.FIVE
    assert setup["target"]==watch["targets"][1]<trigger["mid"]<trigger["target"]==t["targets"][1]
    receipt, = [a for a in ref["accounts"]["all"]["accepted"] if a["event"]==ORDER]
    assert abs(receipt["net"]-t["net_r"]*receipt["risk"])<1.e-8
    frame,digest = c.bars(SYMBOL,*chain.WINDOWS["recent"])
    assert digest==source["instruments"][SYMBOL]["ohlc_sha256"]
    exits = sorted(leg["exit_time"] for leg in t["legs"])
    prices = dict(first=t["targets"][0],structure=setup["target"],weekly_mid=trigger["mid"],
                  monday_high=trigger["target"])
    timeline = levels(frame,t["time"],exits[-1],prices)
    assert [timeline[k]["high"] for k in ("first","monday_high")]==exits
    return dict(quote=t["time"],price=t["price"],stop=t["stop"],net_r=t["net_r"],net=receipt["net"],
                parent=parent,observed=watch["time"],signal=trigger["t"],timeline=timeline,sha=digest)


def main(root):
    out = root/"okx26-mac-eth-week.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening = slow.load()
    prior = p.archive(INPUT,DIGEST)
    assert slow.DIGEST in prior["inputs"] and all(prior[k]==result[k] for k in ("risk","costs","versions"))
    week = pace.week_window(o.millis(WEEK)+p.DAY)
    assert week["week"]==WEEK
    result.update(week=week,post_hoc=True,unchanged={})
    result["inputs"].append(DIGEST)
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,live.__file__,q.__file__,
                    chain.omit.__file__,pace.__file__,chain.first.__file__,c.__file__])})
    for name,(start,end) in chain.WINDOWS.items():
        ref = prior["periods"][name]
        if end<=week["start"] or start>=week["expires"]:
            assert all(v["time"]<week["start"] for v in ref["proof"].values())
            result["unchanged"][name] = {k:v["end"] for k,v in ref["accounts"].items()}
            continue
        assert name=="recent"
        full,_,market,grid,_ = opening(name)
        keep = {k for k,r in ref["proof"].items() if r["parents"]}
        book = q.pc.subset(full,keep)
        chain.check_book(book,ref["accounts"],market,grid)
        day = landmarks(result,full,ref)
        drop = omitted(book["tickets"])
        assert ORDER in drop
        record = q.audit(name,book,ref["accounts"],market,grid,keep-drop)
        for label,now in record["accounts"].items():
            prior_account = ref["accounts"][label]
            impact = chain.omit.effect(prior_account,now,drop)
            now.update(deletion=impact,original=prior_account["end"])
        result["periods"][name] = dict(record,omitted=sorted(drop),eth=day)
        print(name,len(drop),day,record["accounts"]["all"]["deletion"],flush=True)
    assert result["periods"].keys()=={"recent"} and len(result["unchanged"])==4
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
