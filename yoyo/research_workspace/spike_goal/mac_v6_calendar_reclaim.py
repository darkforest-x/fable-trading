"""Test a new native quote after a stopped original calendar plan recovers its entry.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_calendar_reclaim <directory>
Only the original calendar publishes exits. The very next broad confirmation
uses up that evidence, regardless of side, price, de-duplication or funding.
"""
from bisect import bisect_left
from collections import Counter, defaultdict
import json
from math import isfinite
from pathlib import Path
import subprocess
import sys

from . import mac_v6_stop_flip as core

m = core.m
RULE = m.RULE.with_name("MacCalendarReclaim.swift")
PREFIX = "CalendarReclaim/"


def build(folder):
    exe = folder/"reclaim"
    subprocess.run(["swiftc", "-O", "-parse-as-library", RULE, "-o", exe], check=True)
    return exe


def packets(inputs, bars):
    """Use M5 close at confirmation, without the delayed quote or the next bar."""
    base, broad, market, grid, labels, gates, _ = inputs
    calendar, notices = core.packets(base, grid, bars)
    by_id = {t["event"]: t for t in base["tickets"] if not t["draw"]}
    assert by_id.keys() == labels.keys() == notices.keys()
    messages, grouped = [], defaultdict(dict)
    for b in calendar:
        if b["kind"] == 0:
            continue
        for k in b["events"]:
            t = by_id[k]
            assert grid[t["i"]] < b["time"] and t["price"] == market[t["symbol"]][0][t["i"]]
            notices[k].update(price=t["price"], side=t["side"], quote=t["time"], scope=b["scope"])
        messages.append(dict(b, entries=[notices[k]["price"] for k in b["events"]]))
    for t in broad["tickets"]:
        if t["draw"]:
            continue
        k, s, i = t["event"], t["symbol"], t["i"]
        at = int(grid[i-1])
        assert i > 0 and gates[k]["signal"] == at == t["time"]-m.o.FIVE
        scope = core.shared.cloud.pace.week_window(at)["week"]+"/"+s
        close = float(market[s][0][:i][-1])
        assert close == bars[s][i-1, 2]
        assert k not in grouped[at, scope]
        grouped[at, scope][k] = t["side"], close
    for (at, scope), group in grouped.items():
        keys = sorted(group)
        assert len({v for _, v in group.values()}) == 1
        messages.append(dict(time=at, scope=scope, events=keys, kind=0,
                             sides=[group[k][0] for k in keys], close=group[keys[0]][1]))
    return sorted(messages, key=lambda x: (x["time"], x["kind"], x["scope"])), notices


def inspect(messages):
    """Read the most recent clean exit only once. Any later settlement overwrites it."""
    state, proof, last = {}, {}, (-1, -1, "")
    for b in messages:
        at, kind, scope = b["time"], b["kind"], b["scope"]
        if (at, kind, scope) <= last or kind not in (0, 1):
            raise ValueError("Out-of-order or split batch")
        last = at, kind, scope
        keys, sides = b["events"], b["sides"]
        assert len(keys) == len(sides) > 0 and set(sides) <= {-1, 1}
        parent = state.pop(scope, None)
        if kind:
            assert len(keys) == len(b["stops"]) == len(b["entries"]) and "close" not in b
            if not all(isfinite(x) and x > 0 for x in b["entries"]):
                raise ValueError("Invalid parent quote")
            if all(b["stops"]) and len(set(sides)) == 1:
                direction = sides[0]
                hurdle = max(direction*p for p in b["entries"])*direction
                state[scope] = (at, direction, hurdle, keys)
            continue
        close = b["close"]
        if not isfinite(close) or close <= 0 or "stops" in b or "entries" in b:
            raise ValueError("Invalid signal data")
        time, direction, hurdle, owners = parent or (None, None, None, [])
        assert time is None or time < at
        for k, side in zip(keys, sides):
            assert k not in proof
            reason = ("none" if not owners else "other_side" if direction != side
                      else "not_reclaimed" if side*(close-hurdle) <= 0 else "reclaimed")
            proof[k] = dict(signal=at, scope=scope, side=side, close=close, prior=time, direction=direction,
                            hurdle=hurdle, parents=owners, reason=reason, supplement=reason == "reclaimed")
    return proof


def verify(messages, exe):
    """Independent reverse join in [previous confirmation, current confirmation)."""
    result = inspect(messages)
    times, exits, last = defaultdict(list), {}, {}
    for b in messages:
        if b["kind"]:
            times[b["scope"]].append(b["time"])
            exits[b["scope"], b["time"]] = b
    for b in messages:
        if b["kind"]:
            continue
        at, s = b["time"], b["scope"]
        j = bisect_left(times[s], at)-1
        prev = exits[s, times[s][j]] if j >= 0 and times[s][j] >= last.get(s, 0) else None
        valid = prev and all(prev["stops"]) and len(set(prev["sides"])) == 1
        for k, side in zip(b["events"], b["sides"]):
            assert result[k]["parents"] == (prev["events"] if valid else [])
            assert result[k]["supplement"] == bool(valid and all(
                side == direction and side*(b["close"]-price) > 0
                for direction, price in zip(prev["sides"], prev["entries"])))
        last[s] = at
    for length in (len(messages)//2, len(messages)):
        prefix = messages[:length]
        expected = {k: result[k] for b in prefix if not b["kind"] for k in b["events"]}
        assert inspect(prefix) == expected
        reply = json.loads(subprocess.check_output([exe], input=json.dumps(prefix, allow_nan=False).encode()))
        assert reply == [d["supplement"] for d in expected.values()]
    return result


def observe(inputs, bars, exe):
    messages, notices = packets(inputs, bars)
    proof = verify(messages, exe)
    assert proof.keys() == inputs[5].keys()
    for v in proof.values():
        for k in v["parents"]:
            q = notices[k]
            assert q["scope"] == v["scope"] and q["status"] == "clean"
            assert q["quote"] < q["time"] == v["prior"] < v["signal"]
    return proof, dict(notices=notices, messages=len(messages),
                       stops=dict(Counter(v["status"] for v in notices.values())),
                       reasons=dict(Counter(v["reason"] for v in proof.values())))


if __name__ == "__main__":
    core.generate(Path(sys.argv[1])/"okx26-mac-v6-calendar-reclaim.json.gz", PREFIX,
                  build, observe, [__file__, RULE])
