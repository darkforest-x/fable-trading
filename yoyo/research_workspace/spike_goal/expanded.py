"""Replay the archived OKX26 events, keeping identical OKX5 native fills and controls.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.expanded <directory>
"""
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from . import capital as c
from . import observe as obs
from . import peers

FUNDING_HASH = "5f1a2cfdb6d2176132f4b6366b82b3b6b34550278ff60a78b61ef964f91e7c37"


def align(ticket, offset):
    """Convert closed-bar offsets from a later listing to the shared portfolio clock."""
    return dict(ticket, i=ticket["i"] + offset, last=ticket["last"] + offset,
                end_i=ticket["end_i"] + offset,
                legs=[dict(leg, j=leg["j"] + offset) for leg in ticket["legs"]])


def reuse(prior, events, symbol, times, digest):
    assert prior["instruments"][symbol]["ohlc_sha256"] == digest
    keep = {r["event"]: r for r in events}
    tickets = [p for p in prior["tickets"] if p["symbol"] == symbol and p["event"] in keep]
    observed = [p for p in tickets if p["draw"] == 0]
    assert len(observed) == len(keep) == len(events)
    for p in observed:
        r = keep[p["event"]]
        assert r["entry_time"] == p["time"] and times[p["end_i"]] == r["expires"]
        assert [r[k] for k in ("entry","model","score","side")] == [p[k] for k in ("price","model","score","side")]
        assert [round(v, 7) for v in r["levels"]] == [p["stop"], *p["targets"]]
    return tickets


def rates_for(ticks, times):
    relevant = [(t, r) for t, r in ticks if times[288] <= t <= times[-1]]
    assert relevant[0][0] == times[288] and relevant[-1][0] == times[-1]
    assert all(0 < b[0] - a[0] <= 28800000 for a, b in zip(relevant, relevant[1:]))
    rates = np.zeros(len(times))
    for t, r in relevant:
        i = times.searchsorted(t)
        assert times[i] == t and np.isfinite(r)
        rates[i] = r
    return rates


def period(name, data, fees, prior):
    start, end = obs.PERIODS[name]
    grid = np.arange(start-288*obs.FIVE, end+obs.FIVE, obs.FIVE)
    rows = [r for b in data["batches"] if b["period"] == name for r in b["rows"]]
    events = list(c.first_events(rows))
    market, instruments, tickets = {}, {}, []
    rng = np.random.default_rng(20261219)
    for s in data["symbols"][1:]:
        group = [r for r in events if r["symbol"] == s]
        if not group:
            instruments[s] = dict(legs=0)
            continue
        left = max(start, peers.ready(data["first"][s]["5m"]))
        frame, digest = c.bars(s, left, end)
        offset = int((left-start) // obs.FIVE)
        times = grid[offset:]
        assert np.array_equal(frame.index.as_unit("ms").asi8, times)
        price = frame.close.values
        rates = rates_for(fees[s]["ticks"], times)
        market[s] = np.pad(price, (offset,0), constant_values=np.nan), np.pad(rates, (offset,0))
        reused = s in prior["instruments"]
        details = dict(ohlc_sha256=digest, start=left, bars=len(frame), reused=reused)
        if reused:
            assert offset == 0
            completed = reuse(prior, group, s, times, digest)
        else:
            digits = 10 if s == "PEPE-USDT-SWAP" else 7
            parents, legs = c.orders(group, frame, times, rng, precision=digits)
            result, audit = c.native(frame, legs, s, tick=float(f"1e-{digits}"))
            c.reconcile(parents, result, times, price, rates)
            completed = [align(t,offset) for t in parents.values()]
            details.update(digits=digits, audit={k:audit[k] for k in
                           ("version","positions","fills","native_fixed_target_accounting_checked")})
        for t in completed:
            assert t["time"] == grid[t["i"]] and grid[t["i"]] >= left
            assert t["price"] == market[s][0][t["i"]]
            assert all(grid[leg["j"]] >= leg["exit_time"] for leg in t["legs"])
        tickets.extend(completed)
        instruments[s] = dict(details, legs=2 * len(completed))
        print(name, s, "reused" if reused else "native", len(completed), flush=True)
    observed = [t for t in tickets if t["draw"] == 0]
    assert len(observed) == len(events) == data["summary"][name]["expanded"]["distinct"]
    accounts = {"all": c.allocate(observed, market, grid)}
    groups = [[t for t in tickets if t["draw"] == j and t["matches"] == 2] for j in range(3)]
    for label, group in zip(("matched","random1","random2"), groups):
        assert {t["event"] for t in group} == {t["event"] for t in groups[0]}
        accounts[label] = c.allocate(group, market, grid)
    return dict(window=[start,end], reviews=len(rows), eligible=sum("levels" in r for r in rows),
                distinct=len(events), matched=len(groups[0]), accounts=accounts, instruments=instruments,
                tickets=tickets)


def main(path):
    out = path / "okx26-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    data = peers.archive(peers.REVIEWS, peers.INPUTS["reviews"])
    old = peers.archive(peers.BASE / "okx5-capital.json.gz", peers.INPUTS["capital"])
    incoming = peers.archive(path / "okx26-funding.json.gz", FUNDING_HASH)
    assert incoming["inputs"] == peers.INPUTS
    fees = {**c.read(peers.BASE, "funding")["data"], **incoming["added"]}
    assert len(fees) == 25 and set(fees) == set(data["symbols"][1:])
    result = dict(created=datetime.now(timezone.utc).isoformat(), inputs=dict(peers.INPUTS, added=FUNDING_HASH),
                  versions=[platform.python_version(),np.__version__,pd.__version__], periods={})
    for name in obs.PERIODS:
        p = period(name, data, fees, old["periods"][name])
        print(name, {k:(v["trades"],v["end"],v["max_dd"]) for k,v in p["accounts"].items()}, flush=True)
        result["periods"][name] = p
    payload = c.pack(result)
    with out.open("xb") as stream:
        stream.write(payload)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
