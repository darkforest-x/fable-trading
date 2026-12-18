"""Replay only changed native contracts, preserving all untouched fills and control clocks.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.depth_capital <directory>
"""
import platform
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

from . import capital as c
from . import confirmation as m
from . import confirmation_capital as cc
from . import concurrency as co
from . import expanded as e
from . import observe as o
from . import peers as p
from . import radar_capital as cap
from . import radar_protected as rp
from . import resonance as r
from . import trap_capital as tc

FEED = "0a2b689976d849b9e27d5f657ea4040b80fef9956e65f094f2796886be513216"


def base_ledgers():
    return (p.archive(m.BASE / "okx26-radar-capital.json.gz", m.PREVIOUS),
            p.archive(rp.BOTH, rp.SHA), p.archive(co.TRAPS, co.SHA))


def join(name, ledgers):
    original, dual, traps = [book["periods"][name] for book in ledgers]
    parts = [original, dual, traps["isolated"]]
    joined = {k: [t for part in parts for t in part[k]] for k in ("tickets", "alternative")}
    joined["instruments"] = {}
    for part in parts:
        for s, v in part["instruments"].items():
            old = joined["instruments"].setdefault(s, v)
            assert old["ohlc_sha256"] == v["ohlc_sha256"] and old["start"] == v["start"]
    joined["accounts"] = {arm: block["accounts"] for arm, block in traps["combined"].items()}
    assert len(set(map(cap.key, joined["tickets"]))) == len(joined["tickets"])
    return joined


def reuse_exact(prior):
    """Prefer the original event over an identical-looking peer with different control draws."""
    base, tickets, flagged = {}, defaultdict(list), defaultdict(list)
    for t in prior["tickets"]:
        tickets[t["event"]].append(t)
        if t["draw"] == 0:
            base[t["event"]] = t
    for t in prior["alternative"]:
        flagged[t["event"]].append(t)
    other = cc.copier(prior)

    def copy(s, digest, parents, offset):
        saved, alt, remaining = [], [], {}
        for k, t in parents.items():
            if t["draw"]:
                continue
            event = t["event"]
            old = base.get(event)
            if old is not None and cc.contract(t, offset) == cc.contract(old):
                assert old["score"] == t["score"] and old["model"] == t["model"]
                saved.extend(tickets[event])
                alt.extend(flagged[event])
            else:
                remaining[k] = t
        rest, extra = other(s, digest, remaining, offset)
        return saved+rest, alt+extra
    return copy


def market_for(name, instruments, fees):
    start, end = o.PERIODS[name]
    grid = np.arange(start-288*o.FIVE, end+o.FIVE, o.FIVE)
    market = {}
    for s, meta in instruments.items():
        left = meta["start"]
        frame, digest = c.bars(s, left, end)
        assert digest == meta["ohlc_sha256"]
        offset = (left-start) // o.FIVE
        assert np.array_equal(frame.index.as_unit("ms").asi8, grid[offset:])
        rates = e.rates_for(fees[s]["ticks"], grid[offset:])
        market[s] = (np.pad(frame.close.values, (offset, 0), constant_values=np.nan),
                     np.pad(rates, (offset, 0)))
    return market, grid


def check(name, prior, replay, fees, changes):
    market, grid = market_for(name, {**prior["instruments"], **replay["instruments"]}, fees)
    prior_rows = {cap.key(t): t for t in prior["tickets"]}
    for t in replay["tickets"]:
        if changes[t["event"]]["change"] == "same":
            assert t == prior_rows[cap.key(t)]
    assert {k for k,v in changes.items() if v["before"]} == {k for k,draw in prior_rows if not draw}
    assert {k for k,v in changes.items() if v["after"]} == {t["event"] for t in replay["tickets"] if not t["draw"]}
    delta = {}
    for arm, accounts in prior["accounts"].items():
        delta[arm] = {}
        before = [t for t in prior["tickets"] if t["event"].startswith(arm+"/")]
        for label, subset in cc.groups(before):
            old = c.allocate(subset, market, grid)
            assert all(old[k] == accounts[label][k] for k in old)
            after = replay["accounts"][arm][label]
            ids = {x["event"] for x in old["accepted"]}
            now = {x["event"] for x in after["accepted"]}
            additions = [a for a in after["accepted"] if changes[a["event"]]["change"] != "same"]
            delta[arm][label] = dict(incremental=after["end"]-old["end"], new_funded=len(additions),
                                     direct=sum(t["net"] for t in additions), removed=sorted(ids-now),
                                     admitted=sorted(now-ids))
    pools = {}
    for label, subset in cc.groups(replay["tickets"]):
        bound = co.ceilings(subset, market, grid)
        assert all(arm[label]["end"] <= bound["upper"] for arm in replay["accounts"].values())
        pools[label] = {k:v for k,v in bound.items() if k != "evidence"}
    print(name, "ceilings", {k: round(v["upper"], 2) for k, v in pools.items()}, flush=True)
    return dict(changes=delta, pooled=pools)


def run(root, out, feed, digest, source, ledgers, previous, *, prior_hashes=None):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    import nautilus_trader
    assert {k: tuple(v) for k, v in feed["windows"].items()} == o.PERIODS
    fees = {**c.read(p.BASE, "funding")["data"],
            **p.archive(r.LEDGER/"okx26-funding.json.gz", e.FUNDING_HASH)["added"]}
    assert set(fees) == set(feed["symbols"][1:])
    engine = dict(versions=[platform.python_version(), np.__version__, pd.__version__, nautilus_trader.__version__],
                  sources={q.name: o.sha(q) for q in map(Path, [__file__, source, cap.__file__, cc.__file__,
                                                               c.__file__, e.__file__, nt.__file__])},
                  inputs=[digest, *(prior_hashes or [m.PREVIOUS, rp.SHA, co.SHA]), c.FILES["funding"], e.FUNDING_HASH])
    for book in ledgers:
        assert book["engine"]["versions"] == engine["versions"]
        assert book["engine"]["sources"]["nautilus_independent.py"] == engine["sources"]["nautilus_independent.py"]
        assert book["risk"] == [c.CAPITAL, c.SLOTS, c.RISK, c.CAP] and book["costs"] == [c.MAKER, c.TAKER, c.SLIP]
    result = dict(engine=engine, costs=ledgers[0]["costs"], risk=ledgers[0]["risk"], seed=20261219, periods={})
    caches = []
    for name in ("primary", "preceding"):
        old = previous(name, ledgers)
        replay, used = cap.period(name, feed, fees, root, engine, arms=tc.ARMS, reuse=reuse_exact(old))
        replay.update(check(name, old, replay, fees, feed["changes"][name]))
        result["periods"][name] = replay
        caches.extend(used)
    packed = c.pack(result)
    with out.open("xb") as stream:
        stream.write(packed)
    for cache in caches:
        cache.unlink()


if __name__ == "__main__":
    path = Path(sys.argv[1])
    target = path / "okx26-depth-capital.json.gz"
    if target.exists():
        raise FileExistsError(target)
    run(path, target, p.archive(path / "okx26-depth.json.gz", FEED), FEED, __file__, base_ledgers(), join)
