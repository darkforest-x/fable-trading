"""Invite native M1-M4 signals crossing the price at the NY week boundary.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_week_cross <directory>
Use only M5 closing prices through the original confirmation. Preserve base
tickets, original funding constraints, quote delay, risk and native legs.
"""
from collections import Counter
import json
from math import isfinite
from pathlib import Path
import subprocess
import sys

import numpy as np

from . import mac_v6_stop_flip as core
from . import mac_v6_warm_support as history

m = core.m
RULE = m.RULE.with_name("MacWeekCross.swift")
PREFIX = "WeekCross/"


def build(folder):
    exe = folder/"cross"
    subprocess.run(["swiftc", "-O", "-parse-as-library", RULE, "-o", exe], check=True)
    return exe


def signal(series, closes, stamp, side):
    """M5 close at NY Monday 00:00 and the two closes ending at this confirmation."""
    if side not in (-1, 1) or len(series) < 2 or len(series) != len(closes) or series[-1] != stamp:
        raise ValueError("Need a signed exact confirmation prefix")
    boundary = core.shared.cloud.pace.week_window(stamp)["start"]
    j = int(series.searchsorted(boundary))
    if series[-2]+m.o.FIVE != stamp or (series[j] != boundary and j):
        raise ValueError("Discontinuous reference")
    close, prior = float(closes[-1]), float(closes[-2])
    ref = float(closes[j]) if series[j] == boundary else None
    values = [prior, close] if ref is None else [prior, close, ref]
    if not all(isfinite(x) and x > 0 for x in values):
        raise ValueError("Bad M5 close")
    reason = ("boundary" if stamp == boundary else "missing" if ref is None else
              "already" if side*(prior-ref) > 0 else "behind" if side*(close-ref) <= 0 else "cross")
    return dict(signal=stamp, boundary=boundary, side=side, prior=prior, close=close,
                reference=ref, reason=reason, supplement=reason == "cross")


def observe(inputs, bars, exe):
    _, broad, market, grid, _, gates, _ = inputs
    groups, sources = {}, {}
    items = sorted((t for t in broad["tickets"] if not t["draw"]), key=lambda t: (t["i"], t["event"]))
    for s in sorted({t["symbol"] for t in items}):
        prices = market[s][0]
        offset = int(np.flatnonzero(np.isfinite(prices))[0])
        times, closes, data = history.prepend(s, grid[offset:], prices[offset:])
        groups[s] = times, closes
        sources[s] = dict(data, offset=offset)
    proof, messages = {}, []
    for t in items:
        k, i, s = t["event"], t["i"], t["symbol"]
        stamp = int(grid[i-1])
        assert i >= 2 and t["time"] == stamp+m.o.FIVE and stamp == gates[k]["signal"]
        times, prices = groups[s]
        stop = int(times.searchsorted(stamp, side="right"))
        info = signal(times[:stop], prices[:stop], stamp, t["side"])
        assert (info["prior"], info["close"]) == tuple(bars[s][i-2:i, 2])
        assert k not in proof
        proof[k] = dict(info, symbol=s)
        messages.append({f: info[f] for f in ("signal", "boundary", "side", "prior", "close", "reference")})
    assert proof.keys() == gates.keys()
    flags = [v["supplement"] for v in proof.values()]
    for length in (len(messages)//2, len(messages)):
        raw = json.dumps(messages[:length], allow_nan=False).encode()
        assert json.loads(subprocess.check_output([exe], input=raw)) == flags[:length]
    return proof, dict(history=sources, reasons=dict(Counter(v["reason"] for v in proof.values())))


if __name__ == "__main__":
    core.generate(Path(sys.argv[1])/"okx26-mac-v6-week-cross.json.gz", PREFIX,
                  build, observe, [__file__, RULE, history.__file__, history.past.__file__])
