"""Price only the newly eligible H1 cloud plan and its paired time controls.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.hour_cloud_capital <directory>
All unaffected windows and arms retain their prior account by identity.
"""
from pathlib import Path
import platform
import sys

import numpy as np
import pandas as pd

from . import capital as c
from . import depth_capital as dc
from . import leaders as l
from . import monday_reclaim_capital as mc
from . import observe as o
from . import peers as p
from . import radar_capital as cap
from . import reclaim as x
from . import reclaim_capital as rc

FEED = "a7e1aef64afeb882c48771b0d8ca3371d4255155d6dec7544b85c03045aa46b5"


def validate(data):
    plans = [(b["period"],r) for b in data["batches"] for r in b["rows"] if "levels" in r]
    # Fail closed if a revised feed requires additional periods or chart accounts.
    assert len(plans) == 1
    name,row = plans[0]
    assert name == "preceding" and row["arm"]=="V3" and row["model"]=="M3-B"
    assert row["follow"] and row["expanding"] and row["entry_time"]==row["t"]+o.FIVE
    assert 0<row["volume"]["retest"]<1<row["volume"]["impulse"]
    assert row["levels"][0]>row["entry"]>row["levels"][1]>row["levels"][2]
    return name,row


def main(root):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    import nautilus_trader
    out = root/"okx26-hour-cloud-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    feed = p.archive(root/"okx26-hour-cloud.json.gz",FEED)
    name,row = validate(feed)
    prior = p.archive(l.BASE/"okx26-quarter-capital.json.gz",l.LEDGER)
    base = prior["periods"][name]
    fees = {**c.read(p.BASE,"funding")["data"],
            **p.archive(rc.r.LEDGER/"okx26-funding.json.gz",rc.e.FUNDING_HASH)["added"]}
    versions = [platform.python_version(),np.__version__,pd.__version__,nautilus_trader.__version__]
    engine = dict(versions=versions,inputs=[FEED,l.LEDGER,*prior["engine"]["inputs"]],
                  sources={q.name:o.sha(q) for q in map(Path,[__file__,nt.__file__,c.__file__,
                                                              cap.__file__,dc.__file__,rc.__file__])})
    assert prior["engine"]["versions"]==versions
    assert prior["engine"]["sources"]["nautilus_independent.py"]==engine["sources"]["nautilus_independent.py"]
    assert prior["costs"]==[c.MAKER,c.TAKER,c.SLIP] and prior["risk"]==[c.CAPITAL,c.SLOTS,c.RISK,c.CAP]
    extra,caches = cap.period(name,feed,fees,root,engine,arms=("V3",),reuse=dc.reuse_exact(base))
    group = mc.joined(base,extra)
    market,grid = dc.market_for(name,group["instruments"],fees)
    alt = {cap.key(t):t for t in group["alternative"]}
    old = [t for t in base["tickets"] if t["event"].startswith("V3/")]
    before = cap.evaluate(old,alt,market,grid)
    assert before==base["accounts"]["V3"]
    updated = old+extra["tickets"]
    after = cap.evaluate(updated,alt,market,grid)
    impact = {}
    for label,subset in rc.cc.groups(updated):
        change = rc.delta(before[label],after[label],{row["event"]})
        marks = c.allocate(subset,market,grid,sample_at=slice(None))
        high = int(np.argmax(marks["sampled_equity"]))
        change.update(peak=float(marks["sampled_equity"][high]),peak_time=int(grid[high]))
        impact[label] = change
        print(label,"previous",before[label]["end"],"new",after[label]["end"],change,flush=True)
    result = dict(engine=engine,period=name,arm="V3",risk=prior["risk"],costs=prior["costs"],
                  seed=prior["seed"],extra=extra,before=before,after=after,impact=impact)
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for cache in caches:
        cache.unlink()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
