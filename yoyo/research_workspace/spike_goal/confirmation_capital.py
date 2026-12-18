"""Compare frozen V4.2 confirmations. Use only existing native fills for identical quotes.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.confirmation_capital <directory>
"""
import platform
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

from . import bound
from . import capital as c
from . import confirmation as m
from . import expanded as e
from . import observe as o
from . import peers as p
from . import radar_capital as cap
from . import resonance as r

FEED = "39c67677bdcfc76f35bb393bb1e073aa7355c249ab523a7a1b56b747809c42d3"


def contract(t, offset=0):
    return (t["symbol"], t["time"], t["end_i"] + offset, t["side"], t["price"], t["stop"], *t["targets"])


def copier(prior):
    by_terms, tickets, alt = {}, defaultdict(list), defaultdict(list)
    for t in prior["tickets"]:
        tickets[t["event"]].append(t)
        if t["draw"] == 0:
            by_terms[contract(t)] = t["event"]
    for t in prior["alternative"]:
        alt[t["event"]].append(t)

    def reuse(symbol, digest, parents, offset):
        if symbol in prior["instruments"]:
            assert prior["instruments"][symbol]["ohlc_sha256"] == digest
        completed, other = [], []
        for t in parents.values():
            if t["draw"] != 0:
                continue
            found = by_terms.get(contract(t, offset))
            if found is None:
                continue
            for src, dst in ((tickets, completed), (alt, other)):
                for old in src[found]:
                    legs = [dict(x, key=t["event"]+x["key"][len(found):]) for x in old["legs"]]
                    dst.append(dict(old, event=t["event"], model=t["model"], score=t["score"],
                                    legs=legs, reused_from=found))
        return completed, other
    return reuse


def groups(tickets):
    yield "all", [t for t in tickets if t["draw"] == 0]
    for i, name in enumerate(("matched", "random1", "random2")):
        yield name, [t for t in tickets if t["draw"] == i and t["matches"] == 2]


def targets(tickets):
    """Independent M1-C parents whose original trigger tagged the lower extension.

    A paid target means a real native limit exit on that half, before the applicable
    stop, protection or expiry. Group controls by the source event, never future prices.
    """
    result = {}
    for name, ts in groups(tickets):
        first = final = 0
        for t in ts:
            assert t["model"] == "M1-C" and t["side"] == 1
            reasons = {leg["key"].rsplit("/", 1)[1]: leg["reason"] for leg in t["legs"]}
            assert set(reasons) == {"0", "1"} and (reasons["1"] != 4 or reasons["0"] == 4)
            first += reasons["0"] == 4
            final += reasons["1"] == 4
        result[name] = dict(n=len(ts), midpoint=first, opposite=final, net_r=sum(t["net_r"] for t in ts))
    return result


def diagnostics(name, data, prior, new, fees):
    start, end = o.PERIODS[name]
    grid = np.arange(start-288*o.FIVE, end+o.FIVE, o.FIVE)
    market = {}
    for s, meta in {**prior["instruments"], **new["instruments"]}.items():
        frame, digest = c.bars(s, meta["start"], end)
        assert digest == meta["ohlc_sha256"]
        offset = int((meta["start"]-start) // o.FIVE)
        rates = e.rates_for(fees[s]["ticks"], grid[offset:])
        market[s] = np.pad(frame.close.values, (offset, 0), constant_values=np.nan), np.pad(rates, (offset, 0))
    rows = {a["event"]: a for b in data["batches"] if b["period"] == name for a in b["rows"] if "levels" in a}
    tickets = prior["tickets"] + new["tickets"]
    assert len(set(map(cap.key, tickets))) == len(tickets)
    assert set(rows) == {t["event"] for t in tickets if not t["draw"]}
    tagged = {}
    for arm in (*cap.ARMS, m.BOTH):
        subset = [t for t in tickets if rows[t["event"]]["arm"] == arm and
                  rows[t["event"]]["swept"] and t["model"] == "M1-C"]
        tagged[arm] = targets(subset)
    # Keep duplicates from distinct radars. The inequality only becomes more generous.
    union = {label: bound.envelope(group, market, grid)["upper_usdt"] for label, group in groups(tickets)}
    return dict(lower_extension=tagged, union_ceiling=union)


def main(path):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    import nautilus_trader
    out = path / "okx26-confirmation-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    feed = p.archive(path / "okx26-confirmation.json.gz", FEED)
    old = p.archive(m.BASE / "okx26-radar-capital.json.gz", m.PREVIOUS)
    assert feed["ledger"] == m.PREVIOUS and feed["reference"] == cap.RADAR
    assert {k: tuple(v) for k, v in feed["windows"].items()} == o.PERIODS
    fees = {**c.read(p.BASE, "funding")["data"],
            **p.archive(r.LEDGER/"okx26-funding.json.gz", e.FUNDING_HASH)["added"]}
    engine = dict(versions=[platform.python_version(), np.__version__, pd.__version__, nautilus_trader.__version__],
                  sources={q.name: o.sha(q) for q in map(Path, [__file__, cap.__file__, c.__file__,
                                                               e.__file__, nt.__file__])},
                  inputs=[FEED, m.PREVIOUS, c.FILES["funding"], e.FUNDING_HASH])
    assert old["engine"]["versions"] == engine["versions"]
    assert old["engine"]["sources"]["nautilus_independent.py"] == engine["sources"]["nautilus_independent.py"]
    assert old["risk"] == [c.CAPITAL, c.SLOTS, c.RISK, c.CAP] and old["costs"] == [c.MAKER, c.TAKER, c.SLIP]
    result = dict(engine=engine, costs=old["costs"], risk=old["risk"], seed=20261219, periods={})
    incoming = dict(feed, batches=[dict(b, rows=[t for t in b["rows"] if t["arm"] == m.BOTH])
                                   for b in feed["batches"]])
    caches = []
    for name in ("primary", "preceding"):
        prior = old["periods"][name]
        new, used = cap.period(name, incoming, fees, path, engine, arms=(m.BOTH,), reuse=copier(prior))
        new.update(diagnostics(name, feed, prior, new, fees))
        print(name, len(new["reused"]), new["union_ceiling"], new["lower_extension"], flush=True)
        result["periods"][name] = new
        caches.extend(used)
    payload = c.pack(result)
    with out.open("xb") as stream:
        stream.write(payload)
    for cache in caches:
        cache.unlink()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
