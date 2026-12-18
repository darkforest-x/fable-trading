"""Nautilus fills for the matched native range experiment.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.radar_capital <directory>
"""
import hashlib
import json
import platform
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from . import bound
from . import capital as c
from . import expanded as e
from . import observe as o
from . import peers as p
from . import resonance as r

RADAR = "1b935fd72bdaf6d74b3e4c99f1cb22cb64d5aa2a6eb37de92b0764c9e940ebed"
ARMS = ("V3", "V4.2")


def alternate(frame, jobs, symbol, tick):
    from yoyo.layers.l3_backtest.nautilus_independent import ExitPolicy, run_native
    policy = ExitPolicy(opposite_hour_exit=False, round_trip_cost=0., target_from_entry=True,
                        target_breakeven=True, intrabar_path="OLHC", monotone_segments=True,
                        fill_maker_fee=c.MAKER, fill_taker_fee=c.TAKER)
    rows, fills, audit = run_native(frame, np.full(len(frame), np.nan), np.zeros(len(frame)),
                                    pd.DataFrame(jobs), policy, tick=tick, symbol=symbol.split("-")[0])
    assert audit["native_fixed_target_accounting_checked"] == len(jobs) == len(rows)
    assert len(fills) == 2 * len(rows)
    return rows


def integer_book(frame, legs, scale):
    """Express large quotes in integer research ticks without changing a single level."""
    raw = frame.to_numpy()
    values = np.rint(raw*scale)
    assert (np.abs(values)<2**53).all() and np.array_equal(values/scale,raw)
    orders = []
    for leg in legs:
        item = dict(leg)
        for key in ("entry","stop","target_price"):
            unit = round(leg[key]*scale)
            assert abs(unit)<2**53 and unit/scale==leg[key]
            item[key] = float(unit)
        item["risk"] = item["side"]*(item["entry"]-item["stop"])
        assert abs(item["risk"]/scale-leg["risk"]) < 1e-9
        orders.append(item)
    return pd.DataFrame(values,index=frame.index,columns=frame.columns),orders


def restore_quotes(rows,scale):
    """Restore quote units after native execution. Unitless native returns stay unchanged."""
    if scale==1:
        return rows
    assert (rows.quantity==1).all()
    for key in ("entry","stop","target_price","exit_price","protection","be_price","framework_commission"):
        rows[key] = rows[key]/scale
    risk = rows.side*(rows.entry-rows.stop)
    assert np.allclose(risk,rows.risk/scale,rtol=0,atol=1e-9)
    rows["risk"] = risk
    assert np.allclose(rows.gross_r,rows.side*(rows.exit_price-rows.entry)/risk,rtol=1e-10,atol=1e-10)
    return rows


def binary_book(frame,legs,digits):
    """Map one quote tick to exactly 2**-12 units to avoid cancellation in fee-protected exits."""
    unit = 2**-12
    grid,orders = integer_book(frame,legs,10**digits)
    values = grid*unit
    assert np.array_equal(values.to_numpy()/unit,grid.to_numpy())
    for item in orders:
        for key in ("entry","stop","target_price","risk"):
            item[key] *= unit
    return values,orders,unit,unit*10**digits


def fills(job,*,binary_btc=False):
    """Keep primary OHLC fills. Separately stress ambiguous parents on the reverse path.

    The alternative replay retains the sibling relationship and every prior bar.
    It is a sensitivity, not a replacement for the native reference path or the tape.
    """
    symbol, start, end, left, digest, parents, legs, digits, rates, cache = job
    frame, current = c.bars(symbol, left, end)
    assert digest == current
    times = frame.index.as_unit("ms").asi8
    price = frame.close.values
    tick = float(f"1e-{digits}")
    offset = (left-start) // o.FIVE
    scale = 1
    if symbol=="BTC-USDT-SWAP" and binary_btc:
        frame,legs,tick,scale = binary_book(frame,legs,digits)
    elif symbol == "BTC-USDT-SWAP":
        # BTC 90750.1 / 1e-7 has a binary residual greater than the native grid tolerance.
        scale = 10**digits
        frame,legs = integer_book(frame,legs,scale)
        tick = 1
    rows, audit = c.native(frame, legs, symbol, tick)
    rows = restore_quotes(rows,scale)
    flags = set(rows.loc[rows.ambiguous != 0, "parent_id"])
    other = {key: dict(parents[key]) for key in sorted(flags)}
    if other:
        inverse = alternate(frame, [j for j in legs if j["parent_id"] in flags], symbol, tick)
        c.reconcile(other, restore_quotes(inverse,scale), times, price, rates)
    c.reconcile(parents, rows, times, price, rates)
    result = dict(symbol=symbol, ohlc_sha256=digest, start=left, bars=len(frame), digits=digits,
                  audit={k: audit[k] for k in ("version", "positions", "fills",
                                               "native_fixed_target_accounting_checked")},
                  tickets=[e.align(t, offset) for t in parents.values()],
                  alternative=[e.align(t, offset) for t in other.values()])
    if scale!=1:
        result["audit"]["quote_scale"] = scale
        if binary_btc:
            result["audit"]["native_tick"] = tick
    data = c.pack(result)
    with cache.open("xb") as stream:
        stream.write(data)
    return cache


def key(t):
    return t["event"], t["draw"]


def downside(tickets, alt):
    """Choose the less profitable whole parent only for the dual-path diagnostic."""
    return [other if (other := alt.get(key(t))) and other["net_r"] < t["net_r"] else t
            for t in tickets]


def evaluate(tickets, alt, market, grid):
    events = [t for t in tickets if t["draw"] == 0]
    groups = {"all": events}
    for j, label in enumerate(("matched", "random1", "random2")):
        groups[label] = [t for t in tickets if t["draw"] == j and t["matches"] == 2]
        assert {t["event"] for t in groups[label]} == {t["event"] for t in groups["matched"]}
    accounts = {}
    for label, group in groups.items():
        actual = c.allocate(group, market, grid)
        lower = downside(group, alt)
        stress = c.allocate(lower, market, grid)
        accepted = {a["event"] for a in actual["accepted"]}
        hits = [t for t in group if key(t) in alt and t["event"] in accepted]
        ceiling = bound.envelope(group, market, grid)["upper_usdt"]
        assert ceiling >= actual["end"] - 1e-6
        accounts[label] = dict(actual, candidates=len(group), ambiguous=len(hits),
                               stress={k: stress[k] for k in ("end", "max_dd", "trades")},
                               subset_ceiling=ceiling)
    return accounts


def tradable_symbols(data, tradables=None):
    """The benchmark stays reference-only unless an incremental feed explicitly names it."""
    chosen = data["symbols"][1:] if tradables is None else tradables
    assert len(chosen)==len(set(chosen)) and set(chosen)<=set(data["symbols"])
    return chosen


def period(name, data, fees, root, engine, *, arms=ARMS, reuse=None, windows=None, partial=False,
           tradables=None, binary_btc=False, previous_non_btc=None):
    start, end = (windows or o.PERIODS)[name]
    grid = np.arange(start-288*o.FIVE, end+o.FIVE, o.FIVE)
    events = list(c.first_events([t for b in data["batches"] if b["period"] == name for t in b["rows"]]))
    market, instruments, tickets, alternative = {}, {}, [], []
    rng = np.random.default_rng(20261219)
    caches = []
    reused = []
    with ProcessPoolExecutor(max_workers=2) as pool:
        futures = []
        for s in tradable_symbols(data,tradables):
            group = [t for t in events if t["symbol"] == s]
            if not group:
                continue
            left = max(start, p.ready(data["first"][s]["5m"]))
            offset = (left-start) // o.FIVE
            frame, digest = c.bars(s, left, end)
            times = grid[offset:]
            assert np.array_equal(frame.index.as_unit("ms").asi8, times)
            rates = e.rates_for(fees[s]["ticks"], times)
            market[s] = (np.pad(frame.close.values, (offset, 0), constant_values=np.nan),
                         np.pad(rates, (offset, 0)))
            digits = 10 if s == "PEPE-USDT-SWAP" else 7
            parents, legs = c.orders(group, frame, times, rng, precision=digits)
            if reuse is not None:
                copied, other = reuse(s, digest, parents, offset)
                already = {t["event"] for t in copied}
                reused.extend(sorted(already))
                tickets.extend(copied)
                alternative.extend(other)
                if partial:
                    existing = {key(t) for t in copied}
                    assert existing <= {key(t) for t in parents.values()}
                    parents = {k: v for k, v in parents.items() if key(v) not in existing}
                else:
                    parents = {k: v for k, v in parents.items() if v["event"] not in already}
                legs = [leg for leg in legs if leg["parent_id"] in parents]
                if not legs:
                    instruments[s] = dict(symbol=s, ohlc_sha256=digest, start=left, bars=len(frame),
                                          digits=digits, reused_only=True)
                    continue
            def receipt_path(metadata):
                stamp = hashlib.sha256(json.dumps([metadata,digest,parents,digits],sort_keys=True).encode()
                                       + rates.tobytes()).hexdigest()
                return root/(".fills-"+stamp+".json.gz")
            binary = binary_btc and s=="BTC-USDT-SWAP"
            cache = receipt_path(dict(engine,btc_quote_unit=2**-12) if binary else engine)
            if previous_non_btc is not None and s!="BTC-USDT-SWAP" and not cache.exists():
                prior = receipt_path(previous_non_btc)
                if prior.exists():
                    cache = prior
            caches.append(cache)
            if not cache.exists():
                futures.append(pool.submit(fills, (s, start, end, left, digest, parents, legs, digits, rates, cache),
                                           binary_btc=binary))
        for f in futures:
            print(name, f.result().name[:16], flush=True)
    for cache in caches:
        with c.gzip.open(cache) as stream:
            item = json.load(stream)
        tickets.extend(item.pop("tickets"))
        alternative.extend(item.pop("alternative"))
        instruments[item["symbol"]] = item
    assert {t["event"] for t in tickets if t["draw"] == 0} == {t["event"] for t in events}
    assert len(set(map(key, tickets))) == len(tickets)
    alt = {key(t): t for t in alternative}
    for t in tickets + alternative:
        assert t["time"] == grid[t["i"]] and market[t["symbol"]][0][t["i"]] == t["price"]
        assert all(grid[l["j"]] >= l["exit_time"] for l in t["legs"])
    accounts = {}
    for arm in arms:
        group = [t for t in tickets if t["event"].startswith(arm + "/")]
        accounts[arm] = evaluate(group, alt, market, grid)
        print(name, arm, {k: (v["trades"], v["end"], v["max_dd"], v["ambiguous"], v["stress"]["end"],
                              v["subset_ceiling"]) for k, v in accounts[arm].items()}, flush=True)
    result = dict(window=[start, end], instruments=instruments, accounts=accounts, tickets=tickets,
                  alternative=alternative)
    if reuse is not None:
        result.update(reused=reused)
    return result, caches


def main(path):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    import nautilus_trader
    out = path / "okx26-radar-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    feed = p.archive(path / "okx26-radar.json.gz", RADAR)
    assert {k: tuple(v) for k, v in feed["windows"].items()} == o.PERIODS
    fees = {**c.read(p.BASE, "funding")["data"],
            **p.archive(r.LEDGER/"okx26-funding.json.gz", e.FUNDING_HASH)["added"]}
    assert set(fees) == set(feed["symbols"][1:])
    engine = dict(versions=[platform.python_version(), np.__version__, pd.__version__, nautilus_trader.__version__],
                  sources={q.name: o.sha(q) for q in map(Path, [__file__, c.__file__, e.__file__, nt.__file__])},
                  inputs=[RADAR, c.FILES["funding"], e.FUNDING_HASH])
    result = dict(engine=engine, costs=[c.MAKER, c.TAKER, c.SLIP], risk=[c.CAPITAL, c.SLOTS, c.RISK, c.CAP],
                  seed=20261219, periods={})
    caches = []
    for name in ("primary", "preceding"):
        result["periods"][name], used = period(name, feed, fees, path, engine)
        caches.extend(used)
    payload = c.pack(result)
    with out.open("xb") as stream:
        stream.write(payload)
    for cache in caches:
        cache.unlink()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
