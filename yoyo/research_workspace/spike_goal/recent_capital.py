"""Replay a frozen rolling policy with an independently initialized account.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.recent_capital <directory>
Keep the original fills when terms, marks and costs match. Sample both controls
again on the new clock. The December control group follows source decisions.
"""
import platform
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from . import capital as c
from . import confirmation_capital as cc
from . import expanded as e
from . import leaders as l
from . import observe as o
from . import peers as p
from . import radar_capital as cap
from . import recent as u
from . import resonance as r

FEED = "402da4fa141feb37ff04d7d52d37b2c7858e09fdd4ae1b5ce92fca132d4da249"
SHIFT = (u.START-o.PERIODS["primary"][0]) // o.FIVE


def move(old, request, offset):
    moved = e.align(old, -SHIFT)
    assert cc.contract(moved) == cc.contract(request, offset)
    assert request["i"] + offset == moved["i"]
    assert all(moved[k] == request[k] for k in ("event", "score", "model", "draw", "risk"))
    return dict(moved, matches=request["matches"])


def reuse(prior, feed, ranks, events):
    first = {t["event"]: t for t in prior["tickets"] if not t["draw"] and t["time"] >= u.START+o.FIVE
             and t["event"].startswith(u.ARM+"/") and (t["model"] != "M4-A" or ranks[t["event"]]["rank"] <= 2)}
    return reuse_shared(prior, feed, first, events)


def reuse_shared(prior, feed, first, events, *, rates=None):
    """Require exact earlier terms, marks and funding for any rolling policy."""
    assert set(first) == {t["event"] for t in events if t["t"] < u.SPLIT}
    flagged = {t["event"]: t for t in prior["alternative"] if not t["draw"]}
    if rates is None:
        rates = {**c.read(p.BASE, "funding")["data"],
                 **p.archive(r.LEDGER/"okx26-funding.json.gz", e.FUNDING_HASH)["added"]}

    def copy(s, digest, parents, offset):
        assert digest == feed["hashes"][s]
        actual = [t for t in parents.values() if not t["draw"] and t["event"] in first]
        if not actual:
            return [], []
        src = prior["instruments"][s]
        left = u.START+offset*o.FIVE
        before, sha = c.bars(s, src["start"], u.SPLIT)
        after, current = c.bars(s, left, u.END)
        assert sha == src["ohlc_sha256"] and current == digest
        common = before.iloc[(left-src["start"])//o.FIVE:]
        assert common.equals(after.iloc[:len(common)])
        assert [t for t in rates[s]["ticks"] if left <= t[0] <= u.SPLIT] == [
            t for t in feed["funding"][s]["ticks"] if t[0] <= u.SPLIT]
        saved = [move(first[t["event"]], t, offset) for t in actual]
        other = [move(flagged[t["event"]], t, offset) for t in actual if t["event"] in flagged]
        return saved, other
    return copy


def marks(replay, feed):
    grid = np.arange(u.START-288*o.FIVE, u.END+o.FIVE, o.FIVE)
    market = {}
    for s, meta in replay["instruments"].items():
        left = meta["start"]
        frame, digest = c.bars(s, left, u.END)
        assert digest == meta["ohlc_sha256"] == feed["hashes"][s]
        offset = (left-u.START)//o.FIVE
        rates = e.rates_for(feed["funding"][s]["ticks"], grid[offset:])
        market[s] = (np.pad(frame.close.values, (offset,0), constant_values=np.nan), np.pad(rates,(offset,0)))
    return market, grid


def december(replay, feed, events):
    market, grid = marks(replay, feed)
    fresh = {t["event"] for t in events if t["t"] >= u.SPLIT}
    tickets = replay["tickets"]
    pos = int(grid.searchsorted(u.SPLIT))
    assert grid[pos] == u.SPLIT
    assert all(t["i"] > pos if t["event"] in fresh else t["last"] <= pos for t in tickets if not t["draw"])
    account = c.allocate([t for t in tickets if not t["draw"]], market, grid, sample_at=[pos])
    before = float(account.pop("sampled_equity")[0])
    assert all(account[k] == replay["accounts"][u.ARM]["all"][k] for k in account)
    alt = {cap.key(t): t for t in replay["alternative"]}
    subset = cap.evaluate([t for t in tickets if t["event"] in fresh], alt, market, grid)
    assert abs(account["end"]-before*subset["all"]["end"]/c.CAPITAL) < 1e-7
    return dict(events=sorted(fresh), accounts=subset, opening=before, change=account["end"]-before)


def main(root):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    import nautilus_trader
    out = root/"okx26-recent-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    feed = p.archive(root/"okx26-recent.json.gz", FEED)
    ledger = p.archive(l.BASE/"okx26-quarter-capital.json.gz", l.LEDGER)
    reference = p.archive(u.RANK_SOURCE, u.RANKS)["periods"]["primary"]
    versions = [platform.python_version(), np.__version__, pd.__version__, nautilus_trader.__version__]
    assert versions == ledger["engine"]["versions"] and tuple(feed["windows"]["recent"]) == (u.START, u.END)
    costs, risk = [c.MAKER, c.TAKER, c.SLIP], [c.CAPITAL, c.SLOTS, c.RISK, c.CAP]
    assert costs == ledger["costs"] and risk == ledger["risk"]
    engine = dict(versions=versions, inputs=[FEED, l.LEDGER, u.RANKS],
                  sources={q.name:o.sha(q) for q in map(Path, [__file__, c.__file__, e.__file__, cap.__file__,
                                                              cc.__file__, u.__file__, nt.__file__])})
    selected = set(feed["selected"])
    batches = [dict(b, rows=[t for t in b["rows"] if "levels" in t and t["event"] in selected])
               for b in feed["batches"]]
    events = [t for b in batches for t in b["rows"]]
    assert len(events) == len(selected) == len(feed["selected"])
    clone = reuse(ledger["periods"]["primary"], feed, reference["events"], events)
    replay, caches = cap.period("recent", dict(feed,batches=batches), feed["funding"], root, engine,
                                arms=(u.ARM,), reuse=clone, windows=u.WINDOWS, partial=True)
    assert set(replay["reused"]) == {t["event"] for t in events if t["t"] < u.SPLIT}
    replay["december"] = december(replay, feed, events)
    print("December isolated, opening and change", replay["december"]["accounts"]["all"]["end"],
          replay["december"]["opening"], replay["december"]["change"])
    payload = c.pack(dict(engine=engine, costs=costs, risk=risk, seed=20261219, periods=dict(recent=replay)))
    with out.open("xb") as stream:
        stream.write(payload)
    for cache in caches:
        cache.unlink()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
