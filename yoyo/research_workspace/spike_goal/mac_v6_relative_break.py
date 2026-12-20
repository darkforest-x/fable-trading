"""Test a signed ratio breakout on native Mac proposals before delayed quotes.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_relative_break <directory>
Consume the registered OKX M5 close fields and compare exact decimal products.
Keep the full calendar, matched timing controls and original Nautilus cash flows.
"""
from collections import Counter
from decimal import Decimal
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

from . import mac_v6_stop_flip as core

m = core.m
RULE = m.RULE.with_name("MacRelativeBreak.swift")
PREFIX = "RelativeBreak/"
BTC = "BTC-USDT-SWAP"
COUNT = 289


def build(folder):
    exe = folder/"relative"
    subprocess.run(["swiftc", "-O", "-parse-as-library", RULE, "-o", exe], check=True)
    return exe


@lru_cache(maxsize=65536)
def _decimal(price):
    v = Decimal(str(price))
    places = max(0, -v.as_tuple().exponent)
    return int(v.scaleb(places)), places


def units(closes):
    """Apply only a within-prefix common scale. Keep the exact displayed decimal."""
    decoded = [_decimal(float(x)) for x in closes]
    places = max(d for _, d in decoded)
    values = [v * 10**(places-d) for v, d in decoded]
    if min(values) <= 0 or max(values) >= 2**64:
        raise ValueError("Cannot encode the full price prefix")
    return values, places


def signal(times, local, btc, at, side):
    """The preceding 288 close ratios exclude the M5 close being tested at at."""
    step = m.o.FIVE
    if (side not in (-1, 1) or at % step or not 0 < len(times) <= COUNT or
            len(times) != len(local) or len(times) != len(btc) or
            times[-1] != at or not np.all(np.diff(times) == step)):
        raise ValueError("Misaligned M5 confirmation prefix")
    values = np.asarray([local, btc], dtype=float)
    if np.isinf(values).any() or (values <= 0).any() or np.isnan(values[:, -1]).any():
        raise ValueError("Invalid confirmation data")
    meta = dict(signal=at, side=side, start=int(times[0]), close=float(local[-1]), btc=float(btc[-1]))
    if len(times) != COUNT or np.isnan(values).any():
        return dict(meta, reason="incomplete", supplement=False), None
    x, xp = units(local)
    y, yp = units(btc)
    # Keep the earliest tied extremum so the witness is deterministic.
    ref = 0
    for j in range(1, COUNT-1):
        if side*(x[j]*y[ref] - x[ref]*y[j]) > 0:
            ref = j
    distance = side*(x[-1]*y[ref] - x[ref]*y[-1])
    packet = dict(side=side, local=x, btc=y)
    digest = sha256(values.astype("<f8", copy=False).tobytes(order="C")).hexdigest()
    reason = "break" if distance > 0 else "tie" if distance == 0 else "inside"
    return dict(meta, reference=int(times[ref]), previous=float(local[ref]), previous_btc=float(btc[ref]),
                places=[xp, yp], signed_difference=str(distance), digest=digest,
                reason=reason, supplement=distance > 0), packet


def check(exe, requests):
    if not requests:
        return
    raw = json.dumps([q for q, _ in requests], allow_nan=False, separators=(",", ":")).encode()
    flags = json.loads(subprocess.check_output([exe], input=raw))
    if flags != [v for _, v in requests]:
        raise ValueError("Native and Python ratio comparisons disagree")


def observe(inputs, bars, exe):
    _, broad, market, grid, _, gates, _ = inputs
    items = sorted((t for t in broad["tickets"] if not t["draw"]), key=lambda t: (t["i"], t["event"]))
    proof, requests, cache = {}, [], {}
    for t in items:
        k, i, s = t["event"], t["i"], t["symbol"]
        assert k not in proof and 0 < i < len(grid)
        at = int(grid[i-1])
        assert at == gates[k]["signal"] and at+m.o.FIVE == t["time"] == grid[i]
        assert (t["side"], s) == (gates[k]["side"], gates[k]["symbol"])
        identity = (s, at, t["side"])
        if identity not in cache:
            history = slice(max(0, i-COUNT), i)
            prices = []
            for symbol in (s, BTC):
                price = market[symbol][0][history]
                assert np.array_equal(price, bars[symbol][history, 2], equal_nan=True)
                prices.append(price)
            decision, message = signal(grid[history], *prices, at, t["side"])
            if message is not None:
                requests.append((message, decision["supplement"]))
                if len(requests) == 512:
                    check(exe, requests)
                    requests.clear()
            cache[identity] = dict(decision, symbol=s)
        proof[k] = cache[identity]
    check(exe, requests)
    assert proof.keys() == gates.keys()
    return proof, dict(reasons=dict(Counter(v["reason"] for v in proof.values())),
                       unique=len(cache), complete=sum(v["reason"] != "incomplete" for v in cache.values()))


if __name__ == "__main__":
    core.generate(Path(sys.argv[1])/"okx26-mac-v6-relative-break.json.gz",
                  PREFIX, build, observe, [__file__, RULE])
