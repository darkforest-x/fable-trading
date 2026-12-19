"""Apply the chart's registered M4-A leader test on the full order pool.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_strong_m4 <directory> <M5 capital SHA>
Only the new M4-A stream requires membership. Preserve every original M15
reclaim position and do not confuse a chart signal with a paper follow-up.
"""
from pathlib import Path
import sys

import numpy as np

from . import after_m1 as chain
from . import capital as c
from . import capacity
from . import chart_leaders as leaders
from . import early_mac_capital as mac
from . import mac_distinct_m4 as prev
from . import mac_five_pool_capital as five
from . import mac_goal_pace as pace
from . import mac_reclaim_weeks as reclaim
from . import mac_slow_charts as slow
from . import mac_union as union
from . import observe as o
from . import peers as p

M5 = p.ROOT/"exp-spike-mac-five-pool-okx26-20261219-v1"/"okx26-mac-five-pool-capital.json.gz"


def restore(digest):
    result,opening = slow.load()
    snapshot = p.archive(M5,digest)
    source = p.archive(five.signal.LATE/"okx26-structure-five.json.gz",five.signal.FEED)
    paid = p.archive(five.signal.LATE/"okx26-structure-five-capital.json.gz",five.LEDGER)
    assert slow.DIGEST in snapshot["inputs"] and five.LEDGER in snapshot["inputs"]
    assert all(snapshot[k]==result[k] for k in ("costs","risk","versions"))
    assert source["symbols"][0]==leaders.b.BTC
    assert {k:tuple(v) for k,v in snapshot["windows"].items()}==chain.WINDOWS
    result["inputs"].extend([digest,five.LEDGER,five.signal.FEED])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,five.__file__,slow.__file__,
         leaders.__file__,leaders.l.__file__,capacity.__file__,pace.__file__,chain.__file__,c.__file__])})
    def start(name):
        base,_,market,grid,_ = opening(name)
        extra = snapshot["early"][name] if name in snapshot["early"] else paid["periods"][name]
        return slow.hour.reference(base,extra,snapshot["periods"][name],market,grid,five.PREFIX)
    return result,start,source


def load(digest):
    result,complete,source = restore(digest)
    small,opening,_ = mac.load(union.ROOT,union.SHA)
    fixed = p.archive(reclaim.ROOT/"okx26-mac-cross-reclaim.json.gz",reclaim.LEDGER)
    assert all(fixed[k]==result[k]==small[k] for k in ("costs","risk","versions"))
    assert reclaim.base.LEDGER in fixed["inputs"] and union.LEDGER in fixed["inputs"]
    result["inputs"].extend([reclaim.LEDGER,union.SHA])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[prev.__file__,prev.route.__file__,
                    mac.__file__,union.__file__,reclaim.__file__,chain.fv.__file__,chain.rc.__file__])})
    def start(name):
        big,_,market,grid = complete(name)
        a,_,_,_,_,other,chart = opening(name)[:7]
        assert (other==grid).all()
        prior = fixed["periods"][name]
        base,copies = chain.extend(a,chart,prior["parents"])
        assert copies==prior["copies"]
        chain.check_book(base,prior["accounts"],market,grid)
        return base,prior["accounts"],big,market,grid
    return result,start,source


def evidence(t,peers,prices,grid):
    """Use the 288 completed M5 intervals ending one close before the entry price."""
    i,s = t["i"]-1,t["symbol"]
    assert i>=288 and grid[i]==t["time"]-o.FIVE and grid[i]-grid[i-288]==p.DAY
    row = leaders.position(peers,s,prices,i)
    return dict(row,signal=int(grid[i]))


def rank(name,items,market,grid,source):
    prices = {s:v[0] for s,v in market.items()}
    first = source["first"]
    start,end = chain.WINDOWS[name]
    peers,proof,extra = {},{},{}
    for t in items:
        if t["draw"] or t["model"]!="M4-A":
            continue
        assert t["side"]==1
        week = pace.week_window(t["time"]-o.FIVE)["start"]
        if week not in peers:
            known = set(capacity.available(first,week))
            peers[week] = [s for s in source["symbols"][1:] if s in known]
            for s in peers[week]:
                if s in prices:
                    continue
                left = max(start,p.ready(first[s]["5m"]))
                frame,extra[s] = c.bars(s,left,end)
                offset = (left-start)//o.FIVE
                assert np.array_equal(frame.index.as_unit("ms").asi8,grid[offset:])
                prices[s] = np.pad(frame.close.values,(offset,0),constant_values=np.nan)
        proof[t["event"]] = evidence(t,peers[week],prices,grid)
    return proof,extra


def main(root,digest):
    out = root/"okx26-mac-strong-m4.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,source = load(digest)
    for name in chain.WINDOWS:
        base,prior,big,market,grid = start(name)
        proof,extra = rank(name,big["tickets"],market,grid,source)
        selected = {k for k,v in proof.items() if v["keep"]}
        record = prev.evaluate(name,(base,prior,big,selected,market,grid))
        result["periods"][name] = dict(record,proof=proof,extra=extra)
        print(name,len(proof),len(selected),record["accounts"]["all"]["m4_wins"],flush=True)
    a,b = [result["periods"][name]["proof"] for name in ("primary","recent")]
    common = {k for k in a.keys()&b.keys() if a[k]["signal"]==b[k]["signal"]}
    assert common and all(a[k]==b[k] for k in common)
    result["shared"] = len(common)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])
