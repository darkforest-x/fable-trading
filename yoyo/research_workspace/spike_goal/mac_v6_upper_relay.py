"""Test the daily M1-D upper mirror as context for archived V3 shorts only.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_upper_relay <directory>
The temporary daily Swift build cannot emit orders into the account. Only
already priced V3 tickets can enter, at their original delayed quotes.
"""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_upper_recovery as upper
from . import mac_v6_daily_routing as route
from . import mac_v6_m3_release as prior

m, watch, day, ref = prior.m, route.watch, route.day, prior.ref
o, D = m.o, m.p.DAY
PREFIX = "D1Upper/"
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_upper_relay"


def instrument(text):
    """Read the chosen range directly. Its short watch annotation omits the recovery flag."""
    return upper.apply_once(text, [
        ("RadarProbe.latest = first.ann }",
         "RadarProbe.latest = first.ann; RadarProbe.upperSweep = range.recoverySweepTime }"),
    ])


def transform(text):
    return instrument(upper.mirror(text))


def source():
    """Read only the current watching head of the isolated upper mirror."""
    return upper.apply_once(watch.source(), [
        ("enum RadarProbe {", "enum RadarProbe {\n    static var upperSweep: Double?"),
        ("static func reset() {", "static func reset() {\n        upperSweep = nil"),
        ("head.kind == .m1c", "head.kind == .m1d"),
        ("let a = RadarProbe.latest, a.isRecovery, let box",
         "let a = RadarProbe.latest, let sweep = RadarProbe.upperSweep, let box"),
        ("a.isLiveRange && a.isLong && head.tradePlan == nil", "a.isLiveRange && !a.isLong && sweep < cut"),
        ('trace.append(["watch":arm,', 'trace.append(["watch":arm, "sweep":Int(sweep)*1000, '
         '"annotated":a.isRecovery, "preview":head.tradePlan != nil,'),
        ('"lower":box.lower, "mid":box.midpoint])', '"upper":box.upper, "mid":box.midpoint])'),
    ])


def calendar(series):
    out = defaultdict(list)
    for s, rows in series.items():
        for r in rows:
            assert r["ready"] < r["broken"] <= r["sweep"]+D <= r["origin"]+D <= r["t"]
            assert r["sweep"] % D == r["origin"] % D == r["t"] % D == 0
            assert 0 < r["low"] < r["mid"] < r["high"] < r["upper"]
            assert r["extreme"] > r["high"]
            group = out[s, r["t"]]
            assert r["watch"] in ("V4.2", "V4.2-both") and all(v["watch"] != r["watch"] for v in group)
            group.append(r)
    return dict(out)


def snapshot(packet, old):
    """Compare SQLite OHLC tuples with the original JSON representation, without rounding."""
    keys = ("symbol", "first_day", "first_cut", "sha", "clip", "cut", "checked",
            "clocks", "clocks_checked", "unchecked")
    for k in keys:
        assert packet[k] == old[k], (packet["symbol"], k)
    diffs = [dict(v, daily=list(v["daily"])) for v in packet["differences"]]
    assert diffs == old["differences"], packet["symbol"]
    assert all(v["time"]+D < day.START for v in diffs)
    return dict({k: packet[k] for k in keys}, differences=diffs)


def capture(target):
    """Verify original OHLC packets and recheck every positive watch on truncated inputs."""
    raw = m.p.archive(watch.SOURCE, watch.native.DIGEST)
    build, fw, paper = o.load_adapter()
    assert raw["minimum_stop"] == paper.MIN_STOP_FRACTION and raw["native"]["engines"] == watch.radar.ENGINES
    assert raw["sources"][day.BRIDGE.name] == o.sha(day.BRIDGE)
    with fw.connect(o.RUNTIME, route.ref.BTC) as db:
        btc = day.old.candles(fw._read(db, route.ref.BTC, "1H", day.old.H,
                                      day.capacity.warm_starts(day.START)["1H"], day.END))
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(max_workers=3) as pool:
        folder = Path(tmp)
        bridge = folder/"main.swift"
        bridge.write_text(source())
        exe = watch.radar.compile_native(build, folder, depth=True, bridge=bridge, transform=transform)
        snapshots, checks, series = {}, {}, {}
        packets = pool.map(lambda s: day.scan(exe, fw, s, raw["first"], btc), raw["symbols"])
        for packet, old in zip(packets, raw["packets"]):
            s = packet["symbol"]
            snapshots[s] = snapshot(packet, old)
            series[s] = [a for a in packet["trace"] if "watch" in a]
        assert len(snapshots) == len(raw["symbols"]) == len(raw["packets"])
        days = calendar(series)
        jobs = [(s, sorted({r["t"] for r in rows})) for s, rows in series.items() if rows]
        for s, observations in pool.map(lambda job: route.observe(exe, fw, raw, job), jobs):
            for row in observations:
                expected = [a for a in series[s] if row["first"] <= a["t"] <= row["day"]]
                assert row["observed"] == expected and expected[-1]["t"] == row["day"]
            checks[s] = [dict(day=r["day"], sha=r["sha"]) for r in observations]
        assert sum(map(len, checks.values())) == len(days)
        result = dict(snapshots=snapshots, series=series, checks=checks, bridge=o.sha(bridge),
                      generated=o.sha(folder/"Source.swift"), engines=watch.radar.ENGINES,
                      adapter=o.sha(Path(fw.__file__)), python=sys.version.split()[0])
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


def select(tickets, grid, days, snapshots):
    """Use the latest two completed UTC daily observations at the source signal, never its quote."""
    result = {}
    for ticket in tickets:
        if ticket["draw"]:
            continue
        key, s, i = ticket["event"], ticket["symbol"], ticket["i"]
        signal = int(ticket["time"])-o.FIVE
        assert key not in result and i >= 1 and grid[i-1] == signal and grid[i] == ticket["time"]
        at = signal//D*D
        modes = []
        if "V3" not in key.split("/"):
            reason = "source"
        elif ticket["side"] != -1:
            reason = "direction"
        elif at < snapshots[s]["first_cut"]:
            reason = "unavailable"
        else:
            prior_day = days.get((s, at-D), [])
            current = days.get((s, at), [])
            modes, reason = route.classify(signal, prior_day+current)
            ids = {(v["watch"], v["key"], v["origin"], v["ready"]) for v in prior_day}
            assert modes == sorted(v["watch"] for v in current if at < signal or
                                   (v["watch"], v["key"], v["origin"], v["ready"]) in ids)
        result[key] = dict(signal=signal, symbol=s, reason=reason, modes=modes, supplement=bool(modes))
    return result


def daily_observer(folder, result):
    path = folder/"daily.gz"
    subprocess.run([o.ROOT/".venv/bin/python", "-m", MODULE, "--capture", path], check=True)
    feed = result["daily"] = m.p.archive(path, o.sha(path))
    days = calendar(feed["series"])
    print("Verified daily upper watches", len(days), flush=True)
    return lambda name, items, grid: select(items, grid, days, feed["snapshots"])


def main(root):
    files = [upper.__file__, route.__file__, route.ref.__file__, day.__file__, day.BRIDGE,
             watch.radar.__file__, watch.radar.BRIDGE, day.old.__file__]
    generate(root/"okx26-mac-v6-upper-relay.json.gz", PREFIX, daily_observer, files, [watch.native.DIGEST])


def generate(target, prefix, observer, files, digests, *, overlap_check=None):
    """Supply one source-only invitation observer to the unmodified calendar and book."""
    if target.exists():
        raise FileExistsError(target)
    old = m.p.archive(ref.REFERENCE, ref.DIGEST)
    clock = m.p.archive(m.rule.clock.SOURCE, m.rule.clock.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    base = m.p.archive(m.frozen.extra.frozen.SOURCE, m.frozen.extra.frozen.SHA)
    gates = m.p.archive(m.policy.shadow.SOURCE, m.policy.shadow.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    for doc in (old, clock, daily, base, gates):
        assert all(result[k] == doc[k] for k in ("risk", "versions", "costs"))
    assert old["locked"] == ref.ceiling.LOCKED == "4/8@2x7"
    assert {n: tuple(v) for n, v in old["windows"].items()} == m.chain.WINDOWS
    assert daily["daily"]["code"] == o.sha(Path(watch.__file__))
    sources = dict(old["sources"])
    for path in map(Path, [prior.priority.__file__, m.__file__, m.src.__file__, m.c.__file__, m.RULE, m.rule.clock.RULE]):
        assert sources[path.name] == o.sha(path)
    for path in map(Path, [__file__, prior.__file__, watch.__file__, m.rule.source.audit.__file__, *files]):
        sources[path.name] = o.sha(path)
    inputs = [*old["inputs"], ref.DIGEST, *digests, m.rule.clock.SHA, m.policy.weeks.SHA,
              m.frozen.extra.frozen.SHA, m.policy.shadow.SHA]
    result.update(locked=old["locked"], windows=old["windows"], sources=sources, inputs=list(dict.fromkeys(inputs)),
                  stress_bars=old["stress_bars"], periods={}, swift_version=subprocess.check_output(["swiftc", "--version"], text=True))
    closed = {k: (end, clock["periods"][k]["contributions"])
              for k, (_, end) in m.rule.source.WINDOWS.items() if k != "recent"}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        observe = observer(folder, result)
        obs = m.rule.clock.build(folder)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        for name in m.EARLIER + m.LATER:
            data = start(name)
            assert m.ranges(data, folder, name) == old["stress_bars"][name]
            with np.load(folder/f"{name}-stress.npz", allow_pickle=False) as file:
                bars = dict(file)
            proof = observe(name, data[2]["tickets"], data[4])
            row = prior.supplement(data, daily["periods"][name], base["periods"][name]["proof"],
                                   gates["periods"][name]["full"]["proof"], closed,
                                   old["periods"][name], folder, obs, bars, proof, prefix)
            result["periods"][name] = row
            a = row["accounts"]["all"]
            print(name, row["triggered"], len(row["added"]), a["movement"]["direct"],
                  round(a["supplemented"]["end"], 2), round(a["supplemented"]["max_dd"]*100, 2), flush=True)
    x, y = (result["periods"][n]["evidence"] for n in ("primary", "recent"))
    shared = [k for k in x.keys() & y.keys() if x[k]["signal"] == y[k]["signal"]]
    assert shared
    if overlap_check is not None:
        shared = overlap_check(result, x, y, shared)
    assert shared and all(x[k] == y[k] for k in shared)
    result["shared"] = len(shared)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    if sys.argv[1] == "--capture":
        capture(Path(sys.argv[2]))
    else:
        main(Path(sys.argv[1]))
