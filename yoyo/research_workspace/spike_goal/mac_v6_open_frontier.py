"""Hindsight bound when skipping a payer leaves no seat occupied.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_open_frontier <directory>
The resulting subsets use future payouts. Never use them for live selection.
"""
import argparse
from bisect import bisect_right
from collections import Counter
import json
import lzma
from math import isclose
from pathlib import Path
import sys

import numpy as np

from . import mac_v6_second_frontier as prior

m, week, CAP, LIMIT = prior.m, prior.week, prior.CAP, prior.LIMIT
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_open_frontier"
SOURCE = m.p.ROOT/"exp-spike-mac-v6-entry-frontier-okx26-20261220-v1"/"okx26-mac-v6-entry-frontier.json.xz"
SHA = "00e2c0bfd80a52438307e4d6e9678a22911eea465d780f04d7417ef934e10fe2"


def connected(rows, first):
    """Generate every nonempty connected funded sequence starting at first, exactly once.

    A release at the next quote permits reuse, but the two legs' changes still
    belong to the same close. Only a strictly later quote starts a new block.
    """
    pending = [((first,), rows[first]["last"])]
    while pending:
        path, end = pending.pop()
        yield path, end
        for j in range(path[-1]+1, len(rows)):
            quote = rows[j]
            if quote["i"] > end:
                break
            live = [rows[k]["symbol"] for k in path if rows[k]["last"] > quote["i"]]
            if len(live) < 2 and quote["symbol"] not in live:
                pending.append((path+(j,), max(end, quote["last"])))


def segment(rows, tape, path, end, scale, fraction, limit):
    """Reprice a connected sequence with the original signed marks and sizing.

    Any feasible prefix starts the block above (1-limit)*CAP. Check that
    rescaling preserves every positive risk request and every open half.
    Refused requests are equivalent to omitting the quote altogether.
    """
    shift = rows[path[0]]["i"]-1
    selected = [dict(rows[j], i=rows[j]["i"]-shift, last=rows[j]["last"]-shift) for j in path]
    checks = []
    nav, _, filled, states = m.weights(selected, tape, end-shift+1, 2, scale, checks, fraction)
    for ask, risk in checks:
        if risk:
            assert risk*(1-limit)*.5 > m.src.EPS
        else:
            basis = scale*ask["equity"]
            assert m.src.BUDGET*basis < ask["reserved"] or 3*basis < ask["nominal"]
    if nav.min() <= 0:
        return "insolvent"
    if len(filled) < len(path):
        assert "budget" in states.values() and set(states.values()) <= {"budget", "funded"}
        return "budget"
    profile = prior.profile(nav)
    return profile if profile["dd"] < limit else "drawdown"


def pareto(candidates):
    """The same suffix applies to all flat paths at this index, including an empty suffix."""
    frontier = []
    for state in sorted(candidates, key=lambda t: (-t[0], -t[1], t[2])):
        if not frontier or state[1] > frontier[-1][1]:
            frontier.append(state)
    return frontier


def optimize(rows, tape, scale, fraction, limit=LIMIT):
    """Skip one quote or take a full connected sequence and resume after its last close."""
    times = [t["i"] for t in rows]
    assert times == sorted(times) and all(t["payer"] and t["last"] > t["i"] for t in rows)
    assert 0 < limit < 1
    incoming = [[] for _ in range(len(rows)+1)]
    incoming[0].append((CAP, 1., ()))
    widths, counts = [], Counter()
    for j in range(len(rows)):
        current = pareto(incoming[j])
        incoming[j].clear()
        widths.append(len(current))
        incoming[j+1].extend(current)
        for path, end in connected(rows, j):
            info = segment(rows, tape, path, end, scale, fraction, limit)
            if isinstance(info, str):
                counts[info] += 1
                continue
            counts["valid"] += 1
            dest = bisect_right(times, end)
            for equity, ratio, earlier in current:
                if ratio*info["low"] <= 1-limit:
                    continue
                factor = info["end"]
                updated = min(ratio*factor, factor/info["high"])
                incoming[dest].append((equity*factor, updated, earlier+path))
                # Bound storage on dense calendars without dropping any nondominated state.
                if len(incoming[dest]) % 4096 == 0:
                    incoming[dest] = pareto(incoming[dest])
    best = pareto(incoming[-1])[0]
    return best, dict(widths=widths, segments=dict(counts), evaluated=sum(counts.values()))


def compare(folder, key, rows, tape, grid, legs, bars, old):
    assert rows == sorted(rows, key=m.frozen.exact.limit.order)
    fraction, cfg = key.split("@")
    slots, scale = map(int, cfg.split("x"))
    assert slots == 2
    payers = [r for r in rows if r["payer"]]
    (wealth, ratio, path), proof = optimize(payers, tape, scale, fraction)
    selected = [payers[i] for i in path]
    nav, orders, actual = week.account(selected, tape, grid, key, legs, bars)
    assert [t["event"] for t in orders] == [t["event"] for t in selected]
    assert isclose(wealth, actual["end"], rel_tol=1e-9)
    assert isclose(ratio, actual["end"]/nav.max(), rel_tol=1e-9)
    assert actual["max_dd"] < LIMIT and wealth >= old["bounded"]["end"]-1e-7
    actual["audit"] = m.audit(selected, tape, grid, cfg, orders, folder/"risk", folder/"seat", fraction)
    actual["passed"] = week.qualified(actual)
    if bars is not None:
        actual["stress_passed"] = week.qualified(actual, stress=True)
    original = old["base"]
    base_nav, _, base = week.account(rows, tape, grid, key, legs, bars)
    week.check_full(base, original, original["orders"])
    base_ids = {r["event"] for r in base["orders"]}
    actual["outside_original"] = sum(r["event"] not in base_ids for r in orders)
    proof.update(base_end=base["end"], base_dd=base["max_dd"], payers=len(payers),
                 reserved_end=old["bounded"]["end"], bounded=actual)
    return proof, [(base, base_nav), (actual, nav)]


def evaluate(folder):
    import pandas as pd
    import vectorbt as vbt
    assert m.o.sha(SOURCE) == SHA
    with lzma.open(SOURCE) as stream:
        old = json.load(stream)
    runtime = [sys.version.split()[0], vbt.__version__, np.__version__, pd.__version__]
    scan = m.p.archive(prior.verify.FILE, prior.verify.DIGEST)
    locked = m.pick({k: scan["periods"][k] for k in m.EARLIER})
    hindsight = sorted(k for k, a in scan["periods"]["recent"]["all"].items() if week.qualified(a))
    assert runtime == old["runtime"] == scan["runtime"] and prior.verify.DIGEST in old["inputs"]
    assert locked == old["locked"] == scan["locked"] and len(hindsight) == 6 and hindsight == old["hindsight"]
    assert old["all_entries"] and old["max_dd"] == LIMIT and old["windows"] == scan["windows"]
    result = dict(runtime=runtime, locked=locked, hindsight=hindsight, periods={}, hindsight_only=True)

    def solve(name, label, key, rows, tape, grid, legs, bars):
        original = old["periods"][name][label]["accounts"][key]
        return compare(folder, key, rows, tape, grid, legs, bars, original)

    prior.matrix(folder, result, solve)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--vectorbt", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    if args.vectorbt:
        evaluate(args.folder)
    else:
        prior.generate(args.folder/"okx26-mac-v6-open-frontier.json.gz", MODULE, [], [SHA], [__file__])
