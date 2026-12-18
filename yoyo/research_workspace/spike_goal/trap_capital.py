"""Assess the incremental Mac M2-D short branch in a separate research ledger only.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.trap_capital <directory>
No live desk, paper permission, model threshold, or existing native fill changes.
"""
import platform
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from . import bound
from . import capital as c
from . import confirmation as m
from . import confirmation_capital as cc
from . import expanded as e
from . import observe as o
from . import peers as p
from . import radar_capital as cap
from . import radar_protected as rp
from . import resonance as r

FEED = "0914e6faeaa15e75addf238a68dfa6c476b897a680cdc68ccfaccd48fa977932"
ARMS = (*cap.ARMS, m.BOTH)


def changes(before, combined):
    origin = {a["event"] for a in before["accepted"]}
    extra = {a["event"] for a in combined["accepted"] if a["model"] == "M2-D"}
    common = {a["event"] for a in combined["accepted"] if a["model"] != "M2-D"}
    assert not extra & origin
    return dict(added=len(extra), removed=sorted(origin-common), released=sorted(common-origin),
                incremental=combined["end"]-before["end"],
                contribution=sum(a["net"] for a in combined["accepted"] if a["event"] in extra))


def mix(name, prior, dual, added, fees):
    start, end = o.PERIODS[name]
    grid = np.arange(start-288*o.FIVE, end+o.FIVE, o.FIVE)
    market = {}
    for data in (prior, dual, added):
        for s, meta in data["instruments"].items():
            if s in market:
                assert prior["instruments"][s]["ohlc_sha256"] == meta["ohlc_sha256"]
                continue
            frame, digest = c.bars(s, meta["start"], end)
            assert digest == meta["ohlc_sha256"]
            offset = (meta["start"]-start) // o.FIVE
            rates = e.rates_for(fees[s]["ticks"], grid[offset:])
            market[s] = np.pad(frame.close.values, (offset, 0), constant_values=np.nan), np.pad(rates, (offset, 0))
    old = {**prior["accounts"], **dual["accounts"]}
    tickets = prior["tickets"] + dual["tickets"] + added["tickets"]
    alt = {cap.key(t):t for a in (prior, dual, added) for t in a["alternative"]}
    assert len(set(map(cap.key, tickets))) == len(tickets)
    result = {}
    for arm in ARMS:
        chosen = [t for t in tickets if t["event"].startswith(arm+"/")]
        existing = [t for t in chosen if t["model"] != "M2-D"]
        for group, items in cc.groups(existing):
            prior_run = c.allocate(items, market, grid)
            assert all(prior_run[k] == old[arm][group][k] for k in prior_run)
        together = cap.evaluate(chosen, alt, market, grid)
        delta = {k: changes(old[arm][k], a) for k, a in together.items()}
        result[arm] = dict(accounts=together, changes=delta)
        print(name, arm, {k: (v["trades"], v["end"], v["max_dd"], delta[k]["added"],
                              delta[k]["incremental"]) for k, v in together.items()}, flush=True)
    union = {k: bound.envelope(items, market, grid)["upper_usdt"] for k, items in cc.groups(tickets)}
    assert all(v >= dual["union_ceiling"][k] - 1e-6 for k, v in union.items())
    print(name, "union", union, flush=True)
    return dict(combined=result, union=union)


def main(root):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    import nautilus_trader
    out = root / "okx26-radar-trap-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(m.BASE / "okx26-radar-capital.json.gz", m.PREVIOUS)
    dual = p.archive(rp.BOTH, rp.SHA)
    previous = p.archive(rp.BOTH.parent / "okx26-confirmation.json.gz", cc.FEED)
    feed = p.archive(root / "okx26-radar-trap.json.gz", FEED)
    assert feed["reference"] == cc.FEED and feed["windows"] == previous["windows"]
    feed.update(symbols=previous["symbols"], first=previous["first"])
    assert all(t["model"] == "M2-D" for b in feed["batches"] for t in b["rows"])
    fees = {**c.read(p.BASE, "funding")["data"],
            **p.archive(r.LEDGER/"okx26-funding.json.gz", e.FUNDING_HASH)["added"]}
    engine = dict(versions=[platform.python_version(), np.__version__, pd.__version__, nautilus_trader.__version__],
                  sources={q.name: o.sha(q) for q in map(Path, [__file__, cap.__file__, c.__file__,
                                                               e.__file__, nt.__file__])},
                  inputs=[FEED, cc.FEED, m.PREVIOUS, rp.SHA, c.FILES["funding"], e.FUNDING_HASH])
    for src in (old, dual):
        assert src["engine"]["versions"] == engine["versions"]
        assert src["engine"]["sources"]["nautilus_independent.py"] == engine["sources"]["nautilus_independent.py"]
        assert src["risk"] == [c.CAPITAL, c.SLOTS, c.RISK, c.CAP] and src["costs"] == [c.MAKER, c.TAKER, c.SLIP]
    result = dict(engine=engine, costs=old["costs"], risk=old["risk"], seed=20261219, periods={})
    caches = []
    for name in ("primary", "preceding"):
        base, other = old["periods"][name], dual["periods"][name]
        terms = dict(tickets=base["tickets"] + other["tickets"], instruments=base["instruments"],
                     alternative=base["alternative"] + other["alternative"])
        added, used = cap.period(name, feed, fees, root, engine, arms=ARMS, reuse=cc.copier(terms))
        comparison = mix(name, base, other, added, fees)
        result["periods"][name] = dict(comparison, isolated=added)
        caches.extend(used)
    packed = c.pack(result)
    with out.open("xb") as stream:
        stream.write(packed)
    for cache in caches:
        cache.unlink()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
