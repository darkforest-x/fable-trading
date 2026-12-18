"""Rolling six-month occupied-slot bound for all three original closed feeds.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.recent_occupied <directory>
Reuse every selected parent and control in the rolling account. Preserve every
other primary-period actual fill, drawing matched clocks over the shifted window.
There is no new rule choice on the December extension.
"""
import platform
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from . import capital as c
from . import concurrency as co
from . import confirmation_capital as cc
from . import expanded as e
from . import funding as f
from . import leaders as l
from . import observe as o
from . import occupied as oc
from . import peers as p
from . import radar_capital as cap
from . import recent as u
from . import recent_capital as uc
from . import resonance as r

BASE = p.ROOT / "exp-spike-quarter-recent-okx26-20261219-v1"
ROLLING = "6616c984bd38375cb071c929fd2b3e8ab3f88211fb00524fb9d037f252413543"


def partition(feed, previous, recent):
    selected = set(feed["selected"])
    assert selected == {t["event"] for t in recent["tickets"] if not t["draw"]}
    batches = [dict(b, rows=[t for t in b["rows"] if "levels" in t and t["event"] not in selected])
               for b in feed["batches"]]
    events = [t for b in batches for t in b["rows"]]
    first = {t["event"]:t for t in previous["tickets"]
             if not t["draw"] and t["time"] >= u.START+o.FIVE and t["event"] not in selected}
    assert len(events) == len({t["event"] for t in events})
    assert set(first) == {t["event"] for t in events if t["t"] < u.SPLIT}
    return batches, events, first


def funding(feed):
    old = {**c.read(p.BASE,"funding")["data"],
           **p.archive(r.LEDGER/"okx26-funding.json.gz",e.FUNDING_HASH)["added"]}
    missing = sorted(set(feed["symbols"][1:])-set(feed["funding"]))

    def load(s):
        return u.history(s, old[s], f.get, max(u.START, p.ready(feed["first"][s]["5m"])))
    with ThreadPoolExecutor(max_workers=2) as pool:
        return dict(zip(missing, pool.map(load, missing)))


def combine(replay, recent, feed):
    market, grid = uc.marks(replay, feed)
    for s,v in recent["instruments"].items():
        assert replay["instruments"][s]["ohlc_sha256"] == v["ohlc_sha256"]
    tickets = replay["tickets"] + recent["tickets"]
    assert len({cap.key(t) for t in tickets}) == len(tickets)
    source = {t["event"]:t for b in feed["batches"] for t in b["rows"] if "levels" in t}
    assert {t["event"] for t in tickets if not t["draw"]} == set(source)
    limits = {}
    for label, group in cc.groups(tickets):
        bound = oc.ceiling(group, market, grid)
        prior = co.ceilings(group, market, grid)
        assert prior["count"] == bound["count"] and prior["clocks"] == bound["clocks"]
        old = recent["accounts"][u.ARM][label]
        chosen = [t for t in group if t["event"] in feed["selected"]]
        check = c.allocate(chosen, market, grid)
        assert all(check[k] == old[k] for k in check)
        assert check["end"] <= bound["upper"] <= prior["upper"]+1e-5
        ids = {t["event"] for t in group}
        if label == "matched":
            matched = ids
        if label.startswith("random"):
            assert matched == ids
        december = sum(source[k]["t"] >= u.SPLIT for k in ids)
        limits[label] = dict(bound, relaxed=prior["upper"], rolling_end=check["end"], december=december)
        print(label, len(group), december, prior["upper"], bound["upper"], flush=True)
    return limits


def main(root):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    import nautilus_trader
    out = root / "okx26-recent-occupied.json.gz"
    if out.exists():
        raise FileExistsError(out)
    feed = p.archive(BASE / "okx26-recent.json.gz", uc.FEED)
    prior = p.archive(l.BASE / "okx26-quarter-capital.json.gz", l.LEDGER)
    rolling = p.archive(BASE / "okx26-recent-capital.json.gz", ROLLING)
    versions = [platform.python_version(), np.__version__, pd.__version__, nautilus_trader.__version__]
    costs, risk = [c.MAKER,c.TAKER,c.SLIP], [c.CAPITAL,c.SLOTS,c.RISK,c.CAP]
    engine = dict(versions=versions, inputs=[uc.FEED, l.LEDGER, ROLLING, c.FILES["funding"], e.FUNDING_HASH],
                  sources={q.name:o.sha(q) for q in map(Path,[__file__,nt.__file__,c.__file__,cap.__file__,
                                                              uc.__file__,u.__file__,co.__file__,oc.__file__])})
    for item in (prior,rolling):
        assert versions == item["engine"]["versions"] and item["costs"] == costs and item["risk"] == risk
        assert item["engine"]["sources"]["nautilus_independent.py"] == engine["sources"]["nautilus_independent.py"]
    previous, recent = prior["periods"]["primary"], rolling["periods"]["recent"]
    batches, events, first = partition(feed, previous, recent)
    added = funding(feed)
    feed["funding"].update(added)
    clone = uc.reuse_shared(previous, feed, first, events)
    replay, caches = cap.period("recent", dict(feed,batches=batches), feed["funding"], root, engine,
                                arms=(), reuse=clone, windows=u.WINDOWS, partial=True)
    assert set(replay["reused"]) == set(first)
    limits = combine(replay, recent, feed)
    payload = c.pack(dict(engine=engine, seed=20261219, risk=risk, costs=costs, added_funding=added,
                          supplemental=replay, limits=limits))
    with out.open("xb") as stream:
        stream.write(payload)
    for path in caches:
        path.unlink()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
