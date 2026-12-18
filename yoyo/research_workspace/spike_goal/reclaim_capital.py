"""Test a single optional native M1-C stream against the immutable rolling leaders.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.reclaim_capital <directory>
The two historical windows are reused research data. The recent window overlaps
the second. The discovery trade remains separate in the attribution.
"""
import platform
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from . import capital as c
from . import confirmation_capital as cc
from . import depth_capital as dc
from . import expanded as e
from . import leaders as l
from . import observe as o
from . import occupied as oc
from . import peers as p
from . import radar_capital as cap
from . import recent as u
from . import recent_capital as uc
from . import recent_occupied as w
from . import reclaim as x
from . import resonance as r

FEED = "dba38b3ec6fe0dbb4d914b4c2021fa3f5593099cae7eff1560e1d9759eaecd0f"
WIDE = p.ROOT / "exp-spike-recent-occupied-okx26-20261219-v1" / "okx26-recent-occupied.json.gz"
EXTRA = "9a9099a6f5f8f8377e97ec18ca0e3c9e32a27af5d9fef40c56723ca7e51dbce4"


def original(name, book, reference):
    if name == "recent":
        return book["tickets"], book["accounts"][u.ARM]
    keep = [t for t in book["tickets"] if t["event"].startswith(u.ARM+"/")]
    return l.select(keep,reference["events"],"leaders"), reference["accounts"][u.ARM]["leaders"]


def delta(before, after, added):
    prior = {a["event"] for a in before["accepted"]}
    current = {a["event"] for a in after["accepted"]}
    direct = [a for a in after["accepted"] if a["event"] in added]
    return dict(added=len(direct), net=sum(a["net"] for a in direct),
                win=sum(a["net"] > 0 for a in direct), displaced=sorted(prior-current),
                indirect=sorted(current-prior-added), delta=after["end"]-before["end"])


def distinct(base, extra):
    """Keep the standing event for identical terms, including its original controls."""
    contracts = {cc.contract(t): t["event"] for t in base if not t["draw"]}
    duplicate = {t["event"]: contracts[cc.contract(t)] for t in extra
                 if not t["draw"] and cc.contract(t) in contracts}
    return [t for t in extra if t["event"] not in duplicate], duplicate


def evaluate(name, replay, previous, ranks, fees, rolling):
    instruments = dict(previous["instruments"])
    for symbol, meta in replay["instruments"].items():
        assert instruments.setdefault(symbol,meta)["ohlc_sha256"] == meta["ohlc_sha256"]
    if name == "recent":
        market, grid = uc.marks(dict(instruments=instruments), rolling)
    else:
        market, grid = dc.market_for(name, instruments, fees)
    alt = {cap.key(t):t for t in previous["alternative"]+replay["alternative"]}
    base, expected = original(name,previous,ranks)
    before = cap.evaluate(base,alt,market,grid)
    extra, duplicate = distinct(base,replay["tickets"])
    added = {t["event"] for t in extra if not t["draw"]}
    assert not added.intersection(t["event"] for t in base)
    combined = base + extra
    results = cap.evaluate(combined,alt,market,grid)
    changes = {}
    for label, subset in cc.groups(combined):
        assert all(before[label][k] == v for k,v in expected[label].items() if k not in ("funded_m4","m4_net"))
        changes[label] = delta(before[label], results[label], added)
        upper = oc.ceiling(subset,market,grid)["upper"]
        assert results[label]["end"] <= upper <= results[label]["subset_ceiling"]+1e-5
        results[label]["slot_cap"] = upper
    targets = cc.targets(replay["tickets"])
    print(name,"combined",[(k,a["trades"],round(a["end"],2),round(a["max_dd"],4))
                           for k,a in results.items()],changes["all"],targets["all"],flush=True)
    return dict(combined=results, before=before, change=changes, targets=targets, duplicate=duplicate)


def load():
    leader = p.archive(u.RANK_SOURCE,u.RANKS)
    original = p.archive(l.BASE/"okx26-quarter-capital.json.gz",l.LEDGER)
    rolling = p.archive(w.BASE/"okx26-recent.json.gz",uc.FEED)
    current = p.archive(w.BASE/"okx26-recent-capital.json.gz",w.ROLLING)
    supplement = p.archive(WIDE,EXTRA)
    rolling["funding"].update(supplement["added_funding"])
    old = {**c.read(p.BASE,"funding")["data"],
           **p.archive(r.LEDGER/"okx26-funding.json.gz", e.FUNDING_HASH)["added"]}
    return leader, original, rolling, current, supplement, old



def actuals(prior, shared=None):
    """Reuse identical actual legs. Each stream still draws its own matching clocks."""
    lookup = cc.copier(prior)

    def copy(symbol, digest, parents, offset):
        saved, other = ([],[]) if shared is None else shared(symbol,digest,parents,offset)
        moved = {t["event"] for t in saved}
        pending = {k:t for k,t in parents.items() if t["event"] not in moved}
        old, flagged = lookup(symbol,digest,pending,offset)
        requests = {t["event"]:t for t in pending.values() if not t["draw"]}
        for rows, target in ((old,saved),(flagged,other)):
            for t in rows:
                if not t["draw"]:
                    request = requests[t["event"]]
                    assert cc.contract(request,offset) == cc.contract(t)
                    target.append(dict(t,matches=request["matches"]))
        return saved, other
    return copy


def main(root):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    import nautilus_trader
    out = root/"okx26-reclaim-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    data = p.archive(root/"okx26-reclaim.json.gz",FEED)
    leader, prior, recent, current, supplement, old = load()
    assert {k:tuple(v) for k,v in data["windows"].items()} == x.WINDOWS
    versions = [platform.python_version(),np.__version__,pd.__version__,nautilus_trader.__version__]
    costs, risk = [c.MAKER,c.TAKER,c.SLIP], [c.CAPITAL,c.SLOTS,c.RISK,c.CAP]
    engine = dict(versions=versions, inputs=[FEED,l.LEDGER,u.RANKS,uc.FEED,w.ROLLING,EXTRA,
                                           c.FILES["funding"],e.FUNDING_HASH],
                  sources={q.name:o.sha(q) for q in map(Path,[__file__,nt.__file__,c.__file__,cap.__file__,
                                                              uc.__file__,cc.__file__,oc.__file__])})
    for item in (prior,current,supplement):
        assert versions == item["engine"]["versions"] == leader["versions"]
        assert item["costs"] == costs and item["risk"] == risk
        assert item["engine"]["sources"]["nautilus_independent.py"] == engine["sources"]["nautilus_independent.py"]
    result = dict(engine=engine, risk=risk, costs=costs, periods={}, seed=20261219)
    caches = []
    for name in x.WINDOWS:
        baseline = (current if name == "recent" else prior)["periods"][name]
        fees = recent["funding"] if name == "recent" else old
        if name == "recent":
            earlier = result["periods"]["primary"]
            first = {t["event"]:t for t in earlier["tickets"] if not t["draw"] and t["time"] >= u.START+o.FIVE}
            events = [t for b in data["batches"] if b["period"] == name for t in b["rows"] if "levels" in t]
            shifted = uc.reuse_shared(earlier,recent,first,events)
            both = {k:baseline[k]+supplement["supplemental"][k] for k in ("tickets","alternative")}
            both["instruments"] = supplement["supplemental"]["instruments"]
            reuse = actuals(both,shifted)
        else:
            reuse = actuals(baseline)
        replay, used = cap.period(name,data,fees,root,engine,arms=("reclaim",),reuse=reuse,
                                  windows=x.WINDOWS,partial=True)
        caches.extend(used)
        replay.update(evaluate(name,replay,baseline,leader["periods"].get(name),fees,recent))
        result["periods"][name] = replay
    payload = c.pack(result)
    with out.open("xb") as stream:
        stream.write(payload)
    for cache in caches:
        cache.unlink()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
