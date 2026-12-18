"""Value the three standalone Mac 15m streams, with same-contract native reuse.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.chart_quarter_capital <directory>
Do not mix H1 and M15 admissions. Historical quotes can supply an identical
order and its time controls. A change of window requires rematching any contract
without a previously established control group in the same window.
"""
from collections import Counter
from pathlib import Path
import platform
import sys

import numpy as np
import pandas as pd

from . import capital as c
from . import chart_quarter as chart
from . import confirmation_capital as cc
from . import depth_capital as dc
from . import monday_reclaim as m
from . import observe as o
from . import occupied as oc
from . import peers as p
from . import radar_capital as cap
from . import recent as u
from . import recent_capital as uc
from . import reclaim as x
from . import reclaim_capital as rc

FEED = "0a66ba491f6ddf91de122c2879b3318109ac1742326fafea5ab2c004ae4b38ac"


def assemble(parts):
    """Earlier streams use different event namespaces. Last exact quote owns its controls."""
    merged = dict(instruments={},tickets=[],alternative=[])
    for part in parts:
        for symbol,meta in part["instruments"].items():
            same = merged["instruments"].setdefault(symbol,meta)
            assert same["ohlc_sha256"] == meta["ohlc_sha256"] and same["start"] == meta["start"]
        for label in ("tickets","alternative"):
            merged[label].extend(part[label])
    assert len(set(map(cap.key,merged["tickets"]))) == len(merged["tickets"])
    return merged


def reuse(previous, shared=None):
    """Use stored controls if the same contract has already run in the requested window."""
    old = cc.copier(previous)

    def copy(s, digest, parents, offset):
        same, flagged = old(s,digest,parents,offset)
        same_events = {t["event"] for t in same}
        for t in same:
            target = parents[t["event"]+"/"+str(t["draw"])]
            assert target["matches"] == t["matches"] and target["score"] == t["score"]
            if not t["draw"]:
                assert cc.contract(target,offset) == cc.contract(t)
        if shared is None:
            return same,flagged
        remaining = {k:v for k,v in parents.items() if v["event"] not in same_events}
        moved,other = shared(s,digest,remaining,offset)
        return same+moved,flagged+other
    return copy


def validate_recovery(replay, reference, events):
    expected = {cc.contract(t):t for t in reference["tickets"] if not t["draw"]}
    ids = {r["event"] for r in events if r["arm"] == "V4.2" and r["recovery"]}
    observed = {cc.contract(t):t for t in replay["tickets"] if not t["draw"] and t["event"] in ids}
    assert len(observed) == len(ids) and observed.keys() == expected.keys()
    index = {cap.key(t): t for t in replay["tickets"]}
    for t in reference["tickets"]:
        if t["draw"]:
            continue
        match = observed[cc.contract(t)]
        assert t["net_r"] == match["net_r"] and match["reused_from"] == t["event"]
        for k in range(t["matches"]+1):
            assert index[(match["event"],k)]["reused_from"] == t["event"]
    return len(ids)


def audit(name, replay, reference, events, fees, recent):
    market, grid = (uc.marks(replay,recent) if name == "recent" else
                    dc.market_for(name,replay["instruments"],fees))
    n = validate_recovery(replay,reference,events)
    groups = {}
    for label, tickets in cc.groups(replay["tickets"]):
        bound = oc.ceiling(tickets,market,grid)
        actual = {a:book[label]["end"] for a,book in replay["accounts"].items()}
        assert max(actual.values()) <= bound["upper"]
        groups[label] = bound
    print(name,"native recovery verified",n,"pooled upper",[(k,b["count"],round(b["upper"],2))
                                                            for k,b in groups.items()],flush=True)
    counts = {}
    for arm,accounts in replay["accounts"].items():
        counts[arm] = {}
        for label,account in accounts.items():
            models = Counter(t["model"] for t in account["accepted"])
            nets = {k:sum(t["net"] for t in account["accepted"] if t["model"]==k) for k in models}
            assert abs(sum(nets.values())-account["end"]+c.CAPITAL) < 1e-6
            counts[arm][label] = dict(trades=dict(models),net=nets)
    return dict(recoveries=n,ceilings=groups,models=counts)



def main(root):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    import nautilus_trader
    out = root/"okx26-chart-quarter-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    feed = p.archive(root/"okx26-chart-quarter.json.gz",FEED)
    reference = p.archive(m.BASE/"okx26-reclaim-capital.json.gz",m.PRIOR)
    _, original, recent, current, supplement, history = rc.load()
    versions = [platform.python_version(),np.__version__,pd.__version__,nautilus_trader.__version__]
    engine = dict(versions=versions, inputs=[FEED,m.PRIOR,*reference["engine"]["inputs"]],
                  sources={q.name:o.sha(q) for q in map(Path,[__file__,nt.__file__,c.__file__,cap.__file__,
                                                              uc.__file__,cc.__file__,oc.__file__])})
    assert reference["costs"] == [c.MAKER,c.TAKER,c.SLIP]
    assert reference["risk"] == [c.CAPITAL,c.SLOTS,c.RISK,c.CAP]
    assert versions == reference["engine"]["versions"]
    assert reference["engine"]["sources"]["nautilus_independent.py"] == engine["sources"]["nautilus_independent.py"]
    assert {k:tuple(v) for k,v in feed["windows"].items()} == x.WINDOWS
    result = dict(engine=engine, risk=reference["risk"], costs=reference["costs"], periods={}, seed=20261219)
    caches = []
    for name in x.WINDOWS:
        verification = reference["periods"][name]
        events = [t for b in feed["batches"] if b["period"]==name for t in b["rows"] if "levels" in t]
        assert len({t["event"] for t in events}) == len(events)
        if name != "recent":
            fees = history
            strategy = reuse(assemble([original["periods"][name],verification]))
        else:
            fees = recent["funding"]
            previous = result["periods"]["primary"]
            first = {t["event"]:t for t in previous["tickets"] if not t["draw"] and t["time"] >= u.START+o.FIVE}
            shift = uc.reuse_shared(previous,recent,first,events)
            strategy = reuse(assemble([current["periods"][name],supplement["supplemental"],verification]),shift)
        replay,used = cap.period(name,feed,fees,root,engine,arms=chart.ARMS,reuse=strategy,
                                 windows=x.WINDOWS,partial=True)
        caches.extend(used)
        result["periods"][name] = replay
        replay.update(audit(name,replay,verification,events,fees,recent))
    payload = c.pack(result)
    with out.open("xb") as stream:
        stream.write(payload)
    for cache in caches:
        cache.unlink()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
