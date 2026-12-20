"""Invite native confirmations that cross back past the prior UTC day's extreme.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_day_reentry <directory>
Only closed M5 lows, highs and the last two closes enter each decision.
The native delayed quote and execution receipts enter subsequent allocation.
"""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

from . import mac_v6_stop_flip as core

m = core.m
RULE = m.RULE.with_name("MacDayReentry.swift")
PREFIX = "DayReentry/"
DAY = 288*m.o.FIVE


def build(folder):
    exe = folder/"reentry"
    subprocess.run(["swiftc", "-O", "-parse-as-library", RULE, "-o", exe], check=True)
    return exe


def signal(times, bars, at, side):
    """Use the full UTC day before the confirmation bar opened. Times are M5 ends."""
    step = m.o.FIVE
    if (side not in (-1, 1) or at % step or len(times) < 2 or bars.shape != (len(times), 3)
            or times[-1] != at or times[-2] != at-step):
        raise ValueError("Expected a signed M5 confirmation prefix")
    prior, close = map(float, bars[-2:, 2])
    if not np.isfinite([prior, close]).all() or min(prior, close) <= 0:
        raise ValueError("Missing confirmation close")
    end = (at-step)//DAY*DAY
    start = end-DAY
    left, right = times.searchsorted([start, end], side="right")
    day = bars[left:right]
    out = dict(signal=at, side=side, prior=prior, close=close, start=start, end=end,
               low=None, high=None, reason="incomplete", supplement=False)
    if len(day) != 288 or np.isnan(day).any():
        return out
    if (times[left] != start+step or times[right-1] != end or not np.all(np.diff(times[left:right]) == step)
            or not np.isfinite(day).all() or np.any(day[:, 0] <= 0)
            or np.any(day[:, 0] > day[:, 2]) or np.any(day[:, 1] < day[:, 2])):
        raise ValueError("Invalid price or UTC sequence")
    low, high = float(day[:, 0].min()), float(day[:, 1].max())
    ref = low if side > 0 else high
    reason = "inside" if side*(prior-ref) >= 0 else "outside" if side*(close-ref) <= 0 else "reentry"
    return dict(out, low=low, high=high, reason=reason, supplement=reason == "reentry")


def observe(inputs, bars, exe):
    _, broad, _, grid, _, gates, _ = inputs
    items = sorted((t for t in broad["tickets"] if not t["draw"]), key=lambda t: (t["i"], t["event"]))
    proof, requests = {}, []
    for item in items:
        k, i, s = item["event"], item["i"], item["symbol"]
        at = int(grid[i-1])
        assert k not in proof and at == gates[k]["signal"] and at+m.o.FIVE == item["time"]
        decision = signal(grid[:i], bars[s][:i, :3], at, item["side"])
        proof[k] = dict(decision, symbol=s)
        requests.append({f: decision[f] for f in ("signal", "end", "side", "low", "high", "prior", "close")})
    assert proof.keys() == gates.keys()
    for n in (len(items)//2, len(items)):
        blob = json.dumps(requests[:n], allow_nan=False).encode()
        flags = json.loads(subprocess.check_output([exe], input=blob))
        assert flags == [v["supplement"] for v in list(proof.values())[:n]]
    return proof, dict(reasons=dict(Counter(v["reason"] for v in proof.values())))


if __name__ == "__main__":
    core.generate(Path(sys.argv[1])/"okx26-mac-v6-day-reentry.json.gz", PREFIX, build, observe, [__file__, RULE])
