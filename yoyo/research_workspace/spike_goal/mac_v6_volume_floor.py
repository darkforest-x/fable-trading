"""Measure only the candle-volume requirements of signed Mac receipts.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_volume_floor <directory>
Use the original OKX vol field without inventing a historical face value.
A recorded candle has no information about depth or queue priority.
"""
from collections import defaultdict
from hashlib import sha256
from math import fsum, isclose, isfinite
from pathlib import Path
import sqlite3
import sys

import numpy as np

from . import mac_v6_stop_distance as stops
from . import mac_v6_maker_touch as maker
from . import mac_v6_room_grid as panel

m, h, prior, edge = stops.m, stops.history, stops.previous, stops.edge
gap = maker.gap


def raw_bars(frames, grid, selected):
    """Read just the registered local bars. Check the open timestamp and all four prices."""
    snapshots = {}
    for symbol, indices in sorted(selected.items()):
        first, prices = frames[symbol]
        path = m.o.RUNTIME/"full-history"/(symbol+".sqlite3")
        rows = snapshots[symbol] = {}
        with sqlite3.connect(path.as_uri()+"?mode=ro", uri=True) as db:
            for j in sorted(indices):
                assert first <= j < len(grid) and grid[j]-grid[j-1] == m.o.FIVE
                at = int(grid[j-1])
                row = db.execute("SELECT t,o,l,h,c,v FROM candles WHERE period='5m' AND t=?", (at,)).fetchone()
                if row is None or row[0] != at or tuple(prices[j-first]) != row[1:5]:
                    raise ValueError(f"Source mismatch for {symbol} at {at}")
                if not isfinite(row[5]) or row[5] < 0:
                    raise ValueError(f"Invalid volume for {symbol} at {at}")
                rows[str(j)] = dict(start=at, open=row[1], low=row[2], high=row[3], close=row[4], vol=row[5])
    return snapshots


def requirements(parts, volume):
    """One account and symbol per bar. Independent trades consume gross, not net, quantity."""
    if not parts or not isfinite(volume) or volume < 0:
        raise ValueError("Invalid candle")
    if any(not isfinite(q) or q <= 0 or not isfinite(price) or price <= 0
           for _, _, q, price in parts):
        raise ValueError("Invalid quantity or price")
    assert len({(k, leg) for k, leg, _, _ in parts}) == len(parts)
    assert all(leg in (-1, 0, 1) for _, leg, _, _ in parts)
    quantity = fsum(part[2] for part in parts)
    amount = fsum(part[2]*part[3] for part in parts)
    return dict(quantity=quantity, notional=amount, minimum=quantity/volume if volume else None,
                entry=any(leg == -1 for _, leg, _, _ in parts),
                exit=any(leg != -1 for _, leg, _, _ in parts), parts=parts)


def group_orders(orders, records):
    """Quote close i can only consume prints from the following bar, ending at i+1."""
    buckets = defaultdict(list)
    for o in orders:
        k, units = o["event"], o["units"]
        t = records[k]
        assert o["i"] == t["i"] and len(t["legs"]) == 2
        buckets[t["symbol"], t["i"]+1].append((k, -1, units, t["entry"]))
        for leg in t["legs"]:
            assert leg["j"] > t["i"]
            buckets[t["symbol"], leg["j"]].append((k, leg["part"], .5*units, leg["fill"]))
    return buckets


def measure(account, lookup, records, prices):
    ref = maker.exposure(account, lookup, records)
    orders = account["orders"]
    buckets = group_orders(orders, records)
    summary, maxima = [], {}
    for (symbol, j), parts in sorted(buckets.items()):
        printed = prices[symbol][str(j)]
        row = dict(symbol=symbol, j=j, **requirements(parts, printed["vol"]))
        if row["minimum"] is not None:
            if symbol not in maxima or summary[maxima[symbol]]["minimum"] < row["minimum"]:
                maxima[symbol] = len(summary)
        summary.append(row)
    total = fsum(v["notional"] for v in summary)
    assert isclose(total, ref["entry"]+ref["exits"], rel_tol=1.e-10)
    assert isclose((total-ref["maker_amount"])*m.c.SLIP, account["components"]["friction"], abs_tol=1.e-6)
    assert sum(len(v["parts"]) for v in summary) == 3*account["trades"]
    unavailable = [o for o in orders if records[o["event"]]["after"]["entire_bar"]]
    return dict(rows=summary, maxima=maxima, trades=len(orders), entry=ref["entry"], exits=ref["exits"],
                zero=sum(x["minimum"] is None for x in summary), bars=len(summary),
                joint=sum(x["entry"] and x["exit"] for x in summary),
                combined=sum(len(x["parts"]) > 1 for x in summary), outside=len(unavailable),
                outside_amount=fsum(o["units"]*records[o["event"]]["entry"] for o in unavailable))


def collect(book, accounts, grid, frames):
    groups = dict(m.chain.cc.groups(book["tickets"]))
    h.prior.early.paired(groups)
    selected, records, tables = defaultdict(set), {}, {}
    for label, items in groups.items():
        lookup = tables[label] = {t["event"]: t for t in items}
        funded = {v["event"] for a in accounts[label].values() for v in a["orders"]}
        for key in sorted(funded):
            t = lookup[key]
            proof = maker.inspect(t, frames, grid)
            proof["after"] = gap.observed(t, frames, grid)
            records.setdefault(label, {})[key] = proof
            selected[t["symbol"]].update([t["i"]+1, *(leg["j"] for leg in t["legs"])])
    prices = raw_bars(frames, grid, selected)
    results = {label: {key: measure(account, tables[label], records[label], prices)
                       for key, account in group.items()} for label, group in accounts.items()}
    return dict(records=records, prices=prices, accounts=results, volume_sha=sha256(m.c.pack(prices)).hexdigest())


def main(root):
    target = root/"okx26-mac-v6-volume-floor.json.gz"
    if target.exists():
        raise FileExistsError(target)
    files = [(h.SOURCE, h.SHA), (prior.SECOND_FILE, prior.SECOND_SHA),
             (edge.receipts.SOURCE, edge.receipts.SHA), (m.policy.weeks.SOURCE, m.policy.weeks.SHA),
             (panel.SOURCE, panel.SHA)]
    first, old, v5, daily, screen = [m.p.archive(*pair) for pair in files]
    result, start = m.policy.weeks.watch.prior.baseline()
    for src in (first, old, v5, daily, screen):
        assert all(src[k] == result[k] for k in ("versions", "costs", "risk"))
    assert screen["windows"] == {**first["windows"], **old["windows"]} and v5["windows"] == old["windows"]
    assert first["locked"] == old["locked"] and first["hindsight"] == old["hindsight"]
    keys = [edge.V5, old["locked"], *old["hindsight"]]
    assert len(set(keys)) == 8 and set(first["accounts"]["all"]) == set(keys)
    sources = dict(screen["sources"])
    for f in map(Path, (__file__, m.c.__file__, m.__file__, maker.__file__, gap.__file__,
                        m.policy.weeks.__file__, h.prior.source.__file__,
                        m.o.ROOT/"yoyo/monitor/full_history_store.py")):
        assert sources.setdefault(f.name, m.o.sha(f)) == m.o.sha(f)
    result.update(inputs=list(dict.fromkeys([*screen["inputs"], *(v for _, v in files)])),
                  sources=sources, keys=keys, locked=old["locked"], windows=screen["windows"],
                  stress_bars=screen["stress_bars"], field="candles.v", unit="raw_vol_unknown_conversion")
    seen = {}
    for n in h.NAMES:
        if n == h.prior.NAME:
            _, (book, market, grid, _, _) = h.prior.source.earlier()
            accounts = first["accounts"]
        else:
            raw, _, broad, market, grid = start(n)
            book = m.policy.weeks.recover(raw, broad, daily["periods"][n]["added"])
            accounts = {l: {edge.V5: v5["periods"][n][l][edge.V5]["base"],
                            **{k: old["periods"][n][l]["accounts"][k]["base"] for k in keys[1:]}}
                        for l in h.CLOCKS}
        assert [grid[288], grid[-1]] == result["windows"][n] and np.all(np.diff(grid) == m.o.FIVE)
        frames = gap.read_ranges(market, grid, screen["stress_bars"][n])
        outcome = result["periods"][n] = collect(book, accounts, grid, frames)
        for symbol, table in outcome["prices"].items():
            for data in table.values():
                assert seen.setdefault((symbol, data["start"]), data) == data
        print(n, len(seen), outcome["accounts"]["all"][old["locked"]]["zero"], flush=True)
    result["unique_bars"] = len(seen)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
