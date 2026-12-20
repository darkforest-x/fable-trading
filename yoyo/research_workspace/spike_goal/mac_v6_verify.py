"""Audit V6.0 archived orders against original native half-leg valuations.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_verify
Read-only. No order search, selection change, or alternative fill model.
"""
from datetime import datetime, timezone, timedelta
from math import fsum

import numpy as np

from . import mac_v6_risk as m, local_calendar as cal

FILE = m.p.ROOT/"exp-spike-mac-v6-fractions-okx26-20261220-v1"/"okx26-mac-v6-fractions.json.gz"
DIGEST = "dd3f895f4a6696811cfeef2bc4d2d161d54ff42dbfcc2569f145357d51a5d9aa"


def local(t):
    return datetime.fromtimestamp(t/1000,timezone(timedelta(hours=8))).isoformat()


def reconcile(key,orders,summary,reference,lookup,grid,market):
    """Sum level PnL directly, independently of the scan's compressed change tape."""
    assert [v["event"] for v in orders]==[v["event"] for v in reference]
    assert abs(fsum(v["net"] for v in orders)+1000-summary["end"])<1.e-6
    assert len(orders)==summary["trades"] and summary["slots"]==2
    nav = np.full(len(grid),1000.)
    prior = []
    scale = summary["scale"]
    fraction = m.EIGHTHS[key.split("@")[0]]/8
    eth = None
    for v in orders:
        t,i = lookup[v["event"]],v["i"]
        assert abs(nav[i]-v["equity"])<1.e-6 and grid[i]==t["time"]
        assert abs(v["risk"]*t["net_r"]-v["net"])<1.e-6
        assert abs(v["units"]*t["risk"]-v["risk"])<1.e-6
        prior = [z for z in prior if z>i]
        assert len(prior)<=1
        cap = nav[i]*scale*min(.01,.75*t["risk"]/t["price"])
        # With two seats the first request must equal the flat-book fraction.
        if not prior:
            assert abs(v["risk"]-cap*fraction)<1.e-6
        else:
            assert v["risk"]<=cap+1.e-6
        prior.append(t["last"])
        vals = m.frozen.exact.limit.hull.signed(t,market,grid)
        flow = vals*v["risk"]/min(.01,.75*t["risk"]/t["price"])
        assert abs(flow[-1]-v["net"])<1.e-6
        nav[i:t["last"]+1] += flow
        nav[t["last"]+1:] += flow[-1]
        if t["event"]==m.rule.archive.ETH:
            eth = dict(net=v["net"],notional=t["price"]*v["units"],time=local(t["time"]),
                       fraction=v["net"]/(summary["end"]-1000))
    assert abs(nav[-1]-summary["end"])<1.e-6
    assert abs(m.c.drawdown(nav)[0]-summary["max_dd"])<1.e-9
    assert eth is not None
    day = cal.segment(grid,nav,*cal.DAY)
    hits = np.flatnonzero(nav>m.TARGET)
    return dict(key=key,eth=eth,before=day["before"],after=day["after"],
                first=local(grid[hits[0]]) if hits.size else None)


def main():
    study = m.p.archive(FILE,DIGEST)
    ref = m.p.archive(m.SOURCE,m.SHA)["periods"]["recent"]["accounts"]["all"]["2"]["accepted"]
    daily = m.p.archive(m.policy.weeks.SOURCE,m.policy.weeks.SHA)
    _,start = m.policy.weeks.watch.prior.baseline()
    raw,_,broad,market,grid = start("recent")
    book = m.policy.weeks.recover(raw,broad,daily["periods"]["recent"]["added"])
    lookup = {v["event"]:v for v in book["tickets"] if not v["draw"]}
    groups = study["periods"]
    assert m.pick({n:groups[n] for n in m.EARLIER})==study["locked"]
    records = study["receipts"]["recent"]
    accounts = groups["recent"]["all"]
    hits = {k for k,a in accounts.items() if a["end"]>m.TARGET and a["max_dd"]<m.src.MAX_DD}
    assert set(records)==hits|{study["locked"]}
    for k in sorted(records):
        result = reconcile(k,records[k],accounts[k],ref,lookup,grid,market)
        print(result)


if __name__=="__main__":
    main()
