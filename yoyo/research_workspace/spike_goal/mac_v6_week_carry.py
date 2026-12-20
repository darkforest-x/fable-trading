"""Use only the previous complete NY week's realized net R to invite native offers.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_week_carry <directory>
Current candidates are queried at confirmation. Quote publication and the
last closed leg are distinct later messages. Control clocks never vote.
"""
from collections import Counter, defaultdict
from math import fsum, isclose, isfinite
from pathlib import Path
import json
import subprocess
import sys

from . import mac_v6_stop_flip as core

m = core.m
week_window = core.shared.cloud.pace.week_window
RULE = m.RULE.with_name("MacWeekCarry.swift")
PREFIX = "WeekCarry/"


def build(folder):
    main = folder/"main.swift"
    main.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let notices = try JSONDecoder().decode([MacWeekCarry.Notice].self, from: data)
var observer = MacWeekCarry()
let flags = notices.compactMap { observer.observe($0) }
FileHandle.standardOutput.write(try JSONEncoder().encode(flags))
""")
    exe = folder/"carry"
    subprocess.run(["swiftc", "-O", RULE, main, "-o", exe], check=True)
    return exe


def scope(start, model, side):
    return f"{start}/{model}/{side}"


def query(key, stamp, model, side, origin):
    """Signal clock, model subtype, side and previously observable coverage boundary only."""
    if stamp < origin or side not in (-1, 1) or not model:
        raise ValueError("Invalid candidate identity or clock")
    current = week_window(stamp)
    previous = week_window(current["start"]-1)
    assert previous["expires"] == current["start"] <= stamp < current["expires"]
    return dict(kind=0, key=key, at=stamp, start=current["start"], end=current["expires"],
                scope=scope(current["start"], model, side), previous=scope(previous["start"], model, side),
                ready=origin <= previous["start"])


def stream(broad, grid):
    """One registration per realized quote. Profit is published at the last leg close only."""
    events, notices = [], {}
    for t in broad["tickets"]:
        if t["draw"]:
            continue
        k, i, j = t["event"], t["i"], t["last"]
        assert k not in notices and 0 < i < j <= t["end_i"] < len(grid)
        assert t["time"] == grid[i] and grid[i-1] == t["time"]-m.o.FIVE
        q = query(k, int(grid[i-1]), t["model"], t["side"], int(grid[288]))
        assert i < j == max(v["j"] for v in t["legs"]) and len(t["legs"]) == 2
        assert all(i < v["j"] and grid[v["j"]-1] <= v["exit_time"] <= grid[v["j"]] for v in t["legs"])
        pnl = {f: .5*fsum(v[f] for v in t["legs"]) for f in m.src.FIELDS}
        assert isclose(pnl["net"], t["net_r"], abs_tol=1.e-9)
        assert isclose(pnl["gross"]-pnl["fees"]-pnl["friction"]-pnl["funding"], pnl["net"], abs_tol=1.e-7)
        quote, final = int(grid[i]), int(grid[j])
        assert q["at"] < quote <= q["end"] and quote < final
        common = {field: q[field] for field in ("key", "start", "end", "scope")}
        events.extend([q, dict(common, kind=1, at=quote), dict(common, kind=2, at=final, net=pnl["net"])])
        notices[k] = dict(quote=quote, final=final, **pnl)
    return sorted(events, key=lambda z: (z["at"], z["kind"], z["key"])), notices


def inspect(events):
    """Read only messages available at a query. Late finalizations cannot repair a closed week."""
    groups, proof, registered, done = {}, {}, {}, set()
    last = (-1, -1)
    for e in events:
        at, kind, k = e["at"], e["kind"], e["key"]
        if (at, kind) < last or kind not in (0, 1, 2):
            raise ValueError("Invalid event order")
        last = at, kind
        if not kind:
            assert k not in proof and "net" not in e and e["start"] <= at < e["end"]
            prior = groups.get(e["previous"])
            if not e["ready"]:
                reason = "partial"
            elif e["start"] == at:
                reason = "boundary"
            elif prior is None:
                reason = "empty"
            elif prior["count"] != prior["closed"]:
                reason = "pending"
            elif prior["net"] > 0:
                reason = "positive"
            else:
                reason = "nonpositive"
            proof[k] = dict(signal=at, scope=e["scope"], previous=e["previous"], reason=reason,
                            supplement=reason == "positive")
            continue
        assert proof[k]["scope"] == e["scope"]
        if kind == 1:
            assert k not in registered and "net" not in e and proof[k]["signal"] < at <= e["end"]
            registered[k] = at, e["end"]
            group = groups.setdefault(e["scope"], dict(count=0, closed=0, net=0., boundary=e["end"]))
            assert group["boundary"] == e["end"]
            group["count"] += 1
        else:
            assert k not in done and registered[k][0] < at and registered[k][1] == e["end"]
            assert isfinite(e["net"])
            done.add(k)
            if at <= e["end"]:
                group = groups[e["scope"]]
                group["closed"] += 1
                group["net"] += e["net"]
    return proof, groups


def verify(events, exe):
    proof, groups = inspect(events)
    buckets, end, checks = defaultdict(dict), {}, {}
    for e in events:
        if e["kind"] == 1:
            buckets[e["scope"]][e["key"]] = None
            end[e["scope"]] = e["end"]
        elif e["kind"] == 2 and e["at"] <= e["end"]:
            buckets[e["scope"]][e["key"]] = e["net"]
    for name, values in buckets.items():
        q = groups[name]
        net = fsum(v for v in values.values() if v is not None)
        assert q["closed"] == sum(v is not None for v in values.values()) and q["count"] == len(values)
        assert isclose(net, q["net"], abs_tol=1.e-11)
        checks[name] = q["closed"] == len(values) and net > 0
    for e in events:
        if not e["kind"]:
            assert end.get(e["previous"], e["start"]) == e["start"]
            independent = e["ready"] and e["start"] < e["at"] and checks.get(e["previous"], False)
            assert independent == proof[e["key"]]["supplement"]
    for length in (len(events)//2, len(events)):
        prefix = events[:length]
        selected = {e["key"]: proof[e["key"]] for e in prefix if not e["kind"]}
        assert inspect(prefix)[0] == selected
        answers = json.loads(subprocess.check_output([exe], input=json.dumps(prefix, allow_nan=False).encode()))
        assert answers == [q["supplement"] for q in selected.values()]
    return proof, groups


def observe(inputs, bars, exe):
    _, broad, _, grid, _, gates, _ = inputs
    events, notices = stream(broad, grid)
    proof, groups = verify(events, exe)
    assert proof.keys() == notices.keys() == gates.keys()
    assert all(v["signal"] == gates[k]["signal"] for k, v in proof.items())
    return proof, dict(notices=notices, groups=groups, messages=len(events),
                       reasons=dict(Counter(v["reason"] for v in proof.values())))


if __name__ == "__main__":
    core.generate(Path(sys.argv[1])/"okx26-mac-v6-week-carry.json.gz", PREFIX, build, observe, [__file__, RULE])
