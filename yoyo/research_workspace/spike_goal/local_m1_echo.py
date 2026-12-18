"""Audit V4.2 dual M1 followed by a weekly V3 M1 at a later decision.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.local_m1_echo <directory>
Only already quoted structural M1 longs are observable references. Reference
targets are never used to choose confirmations. The weekly midpoint and high
are counted only when the original limit orders actually filled.
"""
from collections import Counter
from pathlib import Path
import sys

from . import after_m1 as chain
from . import after_mid as mid
from . import capital as c
from . import chart_pooled as cp
from . import observe as o
from . import peer_cloud_capital as pc


def links(a,b,arm="V4.2-both",models=("M1-A","M1-C")):
    """Look up quoted V4.2 plans by symbol and expiry at the weekly signal close."""
    def long(t):
        return not t["draw"] and t["side"]==1 and t["model"] in ("M1-A","M1-C")

    rows = [(t["time"],0,t) for t in a if long(t) and t["event"].startswith(arm+"/")]
    followers = [t for t in b if not t["draw"] and t["side"]==1 and t["model"] in models]
    aliases = cp.representatives(followers)
    rows.extend((t["time"]-o.FIVE,1,t) for t in followers if t["event"] not in aliases)
    active,selected = {},{}
    for at,source,t in sorted(rows,key=lambda r:(r[0],r[1],-r[2]["score"],r[2]["event"])):
        key = t["symbol"],t["end_i"]
        if not source:
            if key not in active or active[key]["time"]<at:
                active[key] = t
        elif key in active:
            earlier = active[key]
            assert t["event"].startswith("V3/") and earlier["time"]<=at<t["time"]
            selected[t["event"]] = earlier["event"]
    return selected,aliases


def payment(t):
    legs = {v["key"].rsplit("/",1)[1]:v for v in t["legs"]}
    assert set(legs)=={"0","1"}
    hits = []
    for j,level in enumerate(t["targets"]):
        leg = legs[str(j)]
        paid = leg["reason"]==4
        if paid:
            assert abs(leg["exit_price"]-level)<1e-8
        hits.append(paid)
    middle,high = hits
    assert not high or middle
    return middle,high


def outcome(t,parent,market,grid):
    """V4 target distance is scaled from the actual quote to the matched quote.

    Check completed closes strictly after entry through final exit or expiry.
    A close on the exit bar does not imply that any additional order filled.
    """
    i,j,last = t["i"],t["last"],t["end_i"]
    assert i<j<=last and t["time"]==grid[i]
    close = market[t["symbol"]][0]
    assert close[i]==t["price"]
    level = parent["upper"] if not t["draw"] else t["price"]*(parent["upper"]/parent["quote"])
    hit = next((n for n in range(i+1,last+1) if close[n]>level),None)
    middle,high = payment(t)
    return dict(symbol=t["symbol"],entry=int(grid[i]),expiry=int(grid[last]),quote=t["price"],
                upper=level,already_above=t["price"]>level,break_close=None if hit is None else int(grid[hit]),
                by_last=hit is not None and hit<=j,midpoint=middle,high=high,levels=t["targets"],net_r=t["net_r"])


def summarize(rows):
    starts = [r for r in rows if not r["already_above"]]
    return dict(n=len(rows),midpoint=sum(r["midpoint"] for r in rows),high=sum(r["high"] for r in rows),
                waiting=len(starts),break_by_exit=sum(r["by_last"] for r in starts),
                break_by_expiry=sum(r["break_close"] is not None for r in starts),
                net_r=sum(r["net_r"] for r in rows))


def profile(a,b,record,market,grid):
    index = {t["event"]:t for t in a["tickets"] if not t["draw"]}
    source = {t["event"]:t for t in b["tickets"] if not t["draw"]}
    parents = record["parents"]
    info = {}
    for k,v in parents.items():
        t,r = source[k],index[v]
        assert t["symbol"]==r["symbol"] and t["end_i"]==r["end_i"]
        info[k] = dict(upper=r["targets"][1],quote=t["price"],earlier=r["time"],decision=t["time"]-o.FIVE)
    book = pc.subset(b,set(parents))
    details = {}
    for label,items in chain.cc.groups(book["tickets"]):
        acc = record["accounts"][label]
        rows = {t["event"]:outcome(t,info[t["event"]],market,grid) for t in items}
        accepted = {v["event"] for v in acc["accepted"]}
        paid = [r for k,r in rows.items() if chain.PREFIX+k in accepted]
        assert len(paid)==acc["impact"]["added"]
        details[label] = dict(rows=rows,signals=summarize(list(rows.values())),funded=summarize(paid))
        if label=="matched":
            matched = set(rows)
        elif label.startswith("random"):
            assert set(rows)==matched
    record.update(details=details,reference=info,parent_count=len(set(parents.values())),
                  by_symbol=dict(Counter(r["symbol"] for r in details["all"]["rows"].values())))
    print("linked",record["parent_count"],details["all"]["signals"],details["all"]["funded"],flush=True)


def main(root):
    out = root/"okx26-local-m1-echo.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening = chain.load(mid.EARLY)
    result["sources"].update({q.name:o.sha(q) for q in map(Path,[__file__,mid.__file__,pc.__file__])})
    for name in chain.WINDOWS:
        a,b,left,_,market,grid = opening(name)
        parents,aliases = links(a["tickets"],b["tickets"])
        record = chain.evaluate(name,a,b,left,market,grid,parents)
        record["aliases"] = aliases
        profile(a,b,record,market,grid)
        result["periods"][name] = record
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
