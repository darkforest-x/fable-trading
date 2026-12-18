"""Only price supplemental NY Monday plans, then merge the fixed underlying ledger.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.monday_reclaim_capital <directory>
All other candidate and control fills stay unchanged. Retrace the standing account
before computing the contribution of Monday decisions and any displaced orders.
"""
from pathlib import Path
import platform
import sys

import numpy as np
import pandas as pd

from . import capital as c
from . import depth_capital as dc
from . import monday_reclaim as m
from . import observe as o
from . import peers as p
from . import radar_capital as cap
from . import recent as u
from . import recent_capital as uc
from . import reclaim as x
from . import reclaim_capital as rc

FEED = "288db475b227d9e7c47b0a4662cc84ab532eb3e4e2a2be2cc8d59fd4d8bba054"


def incremental(data):
    batches = []
    for b in data["batches"]:
        added = set(data["changes"][b["period"]]["add"])
        rows = [t for t in b["rows"] if "levels" in t and t["event"] in added]
        if rows:
            assert b.get("monday")
            batches.append(dict(b,rows=rows))
    for name in x.WINDOWS:
        rows = [t["event"] for b in batches if b["period"] == name for t in b["rows"]]
        assert sorted(rows) == sorted(data["changes"][name]["add"])
    return dict(data,batches=batches)


def joined(existing, extra):
    assert not {a["event"] for a in existing["tickets"]} & {a["event"] for a in extra["tickets"]}
    instruments = dict(existing["instruments"])
    for s,v in extra["instruments"].items():
        prior = instruments.setdefault(s,v)
        assert v["start"] == prior["start"] and v["ohlc_sha256"] == prior["ohlc_sha256"]
    return dict(instruments=instruments,tickets=existing["tickets"]+extra["tickets"],
                alternative=existing["alternative"]+extra["alternative"])


def confirm(tickets,alt,market,grid,reference):
    actual = cap.evaluate(tickets,alt,market,grid)
    for label,group in rc.cc.groups(tickets):
        actual[label]["slot_cap"] = rc.oc.ceiling(group,market,grid)["upper"]
    assert actual == reference


def main(root):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    import nautilus_trader
    out = root/"okx26-monday-reclaim-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    prior = p.archive(m.BASE/"okx26-reclaim-capital.json.gz",m.PRIOR)
    data = p.archive(root/"okx26-monday-reclaim.json.gz",FEED)
    new = incremental(data)
    leader, original, recent, current, supplement, fees = rc.load()
    versions = [platform.python_version(),np.__version__,pd.__version__,nautilus_trader.__version__]
    engine = dict(versions=versions,inputs=[FEED,m.PRIOR,*prior["engine"]["inputs"]],
                  sources={q.name:o.sha(q) for q in map(Path,[__file__,nt.__file__,c.__file__,cap.__file__,
                                                              uc.__file__,rc.__file__])})
    assert versions == prior["engine"]["versions"]
    assert prior["risk"] == [c.CAPITAL,c.SLOTS,c.RISK,c.CAP] and prior["costs"] == [c.MAKER,c.TAKER,c.SLIP]
    assert engine["sources"]["nautilus_independent.py"] == prior["engine"]["sources"]["nautilus_independent.py"]
    result = dict(engine=engine,costs=prior["costs"],risk=prior["risk"],periods={},seed=20261219)
    caches = []
    for name in x.WINDOWS:
        old = prior["periods"][name]
        base = (current if name == "recent" else original)["periods"][name]
        prices = recent["funding"] if name == "recent" else fees
        reuse = None
        if name == "recent":
            earlier = result["periods"]["primary"]["increment"]
            first = {t["event"]:t for t in earlier["tickets"] if not t["draw"] and t["time"]>=u.START+o.FIVE}
            events = [t for b in new["batches"] if b["period"]==name for t in b["rows"]]
            reuse = uc.reuse_shared(earlier,recent,first,events)
        extra, used = cap.period(name,new,prices,root,engine,arms=("reclaim",),reuse=reuse,
                                 windows=x.WINDOWS,partial=True)
        caches.extend(used)
        all_days = joined(old,extra)
        book = dict(instruments={**base["instruments"],**all_days["instruments"]})
        market, grid = (uc.marks(book,recent) if name=="recent" else
                        dc.market_for(name,book["instruments"],prices))
        base_tickets, _ = rc.original(name,base,leader["periods"].get(name))
        existing, _ = rc.distinct(base_tickets,old["tickets"])
        alt = {cap.key(t):t for t in base["alternative"]+all_days["alternative"]}
        confirm(base_tickets+existing,alt,market,grid,old["combined"])
        complete = rc.evaluate(name,all_days,base,leader["periods"].get(name),prices,recent)
        add = set(data["changes"][name]["add"])
        changes = {k:rc.delta(old["combined"][k],a,add) for k,a in complete["combined"].items()}
        solo = cap.evaluate(all_days["tickets"],alt,market,grid)
        result["periods"][name] = dict(increment=extra, accounts=solo, monday_change=changes,**complete)
        print(name,"Monday added",changes["all"],"standalone",solo["all"]["end"],flush=True)
    payload = c.pack(result)
    with out.open("xb") as stream:
        stream.write(payload)
    for cache in caches:
        cache.unlink()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
