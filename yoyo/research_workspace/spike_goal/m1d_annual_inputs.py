"""Restore old M1-D marks and reconcile new native trade windows with scan OHLC.

The preceding half ends before the REST funding history window. Cover the UTC
boundary from the following UTC+8 monthly archive rather than a synthetic rate.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

import numpy as np

from . import m1d_annual_roster as a
from . import m1d_annual_scan as sc

w, b, mk, h, o, e = a.w, a.b, a.mk, a.h, a.o, a.e
INPUTS = "okx288-inputs.json.gz"


def tails():
    period = b.read("okx288-execution-inputs.json.gz")["period"]
    packet = b.read("okx288-scan.json.gz")["packets"]["current"]
    orders = b.read("okx288-added-orders.json.gz")["book"]
    return w.feed.right_group(period, packet, orders, {})


def restore(client):
    original = e.a.existing()
    return w.feed.fetch_slices(
        {n: original[n] for n in a.HALVES}, client
    ), w.feed.fetch_slices({"extra": (tails(), None)}, client)


def stamps(market, s, first, end):
    if end > o.millis("2026-06-01"):
        return mk.restore_rates(market, s, first, end)
    data = {}
    archives = {}
    for mo in mk.months(first, end):
        values, url, digest = market.done["fees", s, mo]
        archives[url] = digest
        start, stop = mk.boundary(mo)
        for t, v in values:
            if not start <= t < stop or t in data or not np.isfinite(v):
                raise ValueError((s, mo, t))
            data[t] = v
    ticks = h.funding.checked(data, first, end)
    step = 3600000
    assert all(t % step == 0 for t, _ in ticks)
    freq = Counter(int(delta) // step for delta in np.diff([t for t, _ in ticks]))
    assert set(freq) <= {1, 2, 4, 6, 8}
    return {"ticks": ticks, "prints": ticks}, {
        "archive": archives,
        "intervals": dict(freq),
        "overlap": 0,
    }


def needed(market, packet):
    return mk.needed(market, {"current": packet})


def feed(market, packet):
    spans = needed(market, packet)

    def keys(offset):
        return sorted(
            {
                (s, m)
                for s, lo, hi in spans
                for m in mk.months(lo + offset, hi)
                if m <= "2026-11"
            }
        )

    with ThreadPoolExecutor(2) as pool:
        rates = pool.submit(market.run, "fees", keys(289 * o.FIVE))
        market.run("months", keys(0))
        count, total = rates.result()
        if count != total or mk.checked(market, spans)[0] != len(spans):
            raise ValueError(market.errors)


def rates(market, packet):
    return {
        s: stamps(market, s, lo + 289 * o.FIVE, hi)
        for s, lo, hi in needed(market, packet)
    }


def collect(market, packet, funding):
    part = deepcopy(market.q)
    prices = {}
    proof = {}
    for sym, left, end in needed(market, packet):
        x, check = market.done["checked", sym, left, end]
        for lo, hi in market.windows[sym, "5m"]:
            old = market.done["checked", sym, lo, hi][0]
            i, j = x[:, 0].searchsorted([max(lo, left), min(hi, end)])
            lft, last = old[:, 0].searchsorted([max(lo, left), min(hi, end)])
            assert i < j and np.array_equal(old[lft:last, :5], x[i:j, :5]), (
                sym,
                lo,
                hi,
            )
        px = x[:, :5]
        part.setdefault("bars", {})[sym] = {
            "ohlc_sha256": hashlib.sha256(px.astype("<f8").tobytes()).hexdigest()
        }
        part.setdefault("funding", {})[sym] = funding[sym][0]
        proof[sym] = {"checks": check, "payments": funding[sym][1]}
        prices[sym] = px.tolist()
    return {"period": part, "proof": proof}, prices


def encode(cache):
    return [
        [s, int(lo), int(hi), src, x.tolist()]
        for (s, lo, hi), (src, x) in sorted(cache.items())
    ]


def prepare(markets, paid, old, tail):
    original = w.feed.archived(e.a.ROOT, "okx60-accounts.json.gz")
    hashes = w.checks(old)
    assert set(map(tuple, hashes)) <= set(map(tuple, original["windows"]))
    assert not old.keys() & tail.keys()
    inputs = {"prior": hashes, "tail": w.checks(tail)}
    doc = a.read(sc.SCAN)
    packets = doc["packets"]
    for name, (_, _, rows) in mk.executable(packets).items():
        if name not in a.HALVES and rows:
            raise ValueError(("Require original retired fill window", name))
    payload = {"old": encode(old), "tail": encode(tail)}
    for n, market, funds in zip(a.HALVES, markets, paid):
        assert doc["inputs"][n] == market.q
        inputs[n], payload[n] = collect(market, packets[n], funds)
    h.save(a.ROOT / INPUTS, inputs)
    return payload
