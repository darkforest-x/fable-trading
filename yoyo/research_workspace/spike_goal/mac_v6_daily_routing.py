"""Rebuild both positive and negative daily relay decisions from the recent broad union.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_v6_daily_routing <directory>
Only source IDs and contractual price terms leave the original receipt loader.
Neither the selected D1Watch names nor any return is input to the routing rule.
"""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import mac_v6_open_gap as gap

native, m = gap.native, gap.m
ref, o, p = native.ref, native.o, native.p
watch, day = ref.watch, ref.day
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_daily_routing"
PREFIX = watch.PREFIX


def inputs(folder):
    record, start = watch.prior.baseline()
    base, _, broad, _, grid = start("recent")

    def project(book):
        rows = {}
        for t in book["tickets"]:
            if t["draw"]:
                continue
            event, i = t["event"], t["i"]
            assert event not in rows and grid[i] == t["time"] and grid[i-1] == t["time"]-o.FIVE
            fields = ("symbol", "model", "time", "score", "price", "stop", "targets", "side")
            rows[event] = dict({k: t[k] for k in fields}, expires=int(grid[t["end_i"]]))
        return rows

    payload = dict(broad=project(broad), base=project(base), inputs=record["inputs"],
                   versions=record["versions"], window=m.chain.WINDOWS["recent"])
    (folder/"candidates.json").write_text(json.dumps(payload, allow_nan=False, default=lambda x: x.item()))


def questions(rows):
    """Use source, direction and signal timestamp alone to request daily observations."""
    jobs = defaultdict(set)
    for key, row in rows.items():
        if "V3" in key.split("/") and row["side"] == 1:
            signal = row["time"]-o.FIVE
            jobs[row["symbol"]].add(signal//p.DAY*p.DAY)
    return {s: sorted(times) for s, times in sorted(jobs.items())}


def clip(packet, first, at):
    """Restrict daily, H4 and BTC H1 histories to a single UTC close before native evaluation."""
    assert first <= at and first % p.DAY == at % p.DAY == 0
    start = max(first, at-p.DAY)
    msg = day.clipped(dict(packet, first=start//1000), at//1000)
    for field, step in (("days", 86400), ("four", 14400), ("btc", 3600)):
        ref.closed(msg[field], step, at//1000)
    return msg


def observe(exe, fw, daily, job):
    symbol, days = job
    record, = [r for r in daily["packets"] if r["symbol"] == symbol]
    packet = ref.daily_packet(fw, symbol, record, daily["first"], days[-1])
    observations = []
    for at in days:
        msg = clip(packet, record["first_cut"], at)
        result = day.old.invoke(exe, msg)
        seen = [v for v in result["trace"] if "watch" in v]
        assert result["clocks"] == 2*((msg["end"]-msg["first"])//86400+1)
        assert all(msg["first"]*1000 <= t["t"] <= at for t in seen)
        observations.append(dict(day=at, first=msg["first"]*1000, sha=result["sha"], observed=seen))
    return symbol, observations


def classify(signal, observed):
    """Use the signal day's watch only, requiring uninterrupted identity at midnight."""
    at = signal//p.DAY*p.DAY
    previous, active = {}, {}
    for item in observed:
        t, arm = item["t"], item["watch"]
        assert t in (at-p.DAY, at) and arm in ("V4.2", "V4.2-both")
        index = active if t == at else previous
        assert arm not in index
        index[arm] = tuple(item[k] for k in ("key", "origin", "ready"))
    modes = sorted(k for k, v in active.items() if at < signal or previous.get(k) == v)
    reason = "allow" if modes else "discontinuous" if active else "absent"
    return modes, reason


def qualify(rows, packets):
    """Do not access quote prices, scores, or exits at confirmation."""
    decisions, eligible = {}, {}
    by_date = {(s, r["day"]): r["observed"] for s, values in packets.items() for r in values}
    for key, row in rows.items():
        s, signal = row["symbol"], row["time"]-o.FIVE
        date = signal//p.DAY*p.DAY
        if "V3" not in key.split("/"):
            reason = "source"
        elif row["side"] != 1:
            reason = "direction"
        else:
            modes, reason = classify(signal, by_date[s, date])
            if modes:
                eligible[key] = dict(symbol=s, signal=signal, day=date, modes=modes, model=row["model"])
        decisions[key] = dict(symbol=s, signal=signal, reason=reason)
    return decisions, eligible


def contract(row):
    return (row["symbol"], row["time"], row["expires"], row["side"], row["price"], row["stop"],
            *row["targets"])


def merge(base, broad, eligible):
    """Compare only same-quote contracts, reserving the standing representative first."""
    existing = {contract(t): k for k, t in base.items()}
    assert len(existing) == len(base)
    picks, aliases, copies, added = {}, {}, {}, []
    for key in sorted(eligible, key=lambda k: (broad[k]["time"], -broad[k]["score"], k)):
        terms, name = contract(broad[key]), PREFIX+key
        if terms in picks:
            aliases[name] = picks[terms]
        else:
            picks[terms] = name
            if terms in existing:
                copies[name] = existing[terms]
            else:
                added.append(name)
    assert len(added)+len(copies)+len(aliases) == len(eligible)
    return dict(added=sorted(added), copies=copies, aliases=aliases)


def differences(actual, expected):
    return dict(extra=sorted(actual.keys()-expected.keys()), missing=sorted(expected.keys()-actual.keys()),
                changed=sorted(k for k in actual.keys() & expected.keys() if actual[k] != expected[k]))


def compare(payload, packets, history, closed, prefix):
    """Look up archived decisions only after scoring all positive and negative questions."""
    base, broad = payload["base"], payload["broad"]
    decisions, eligible = qualify(broad, packets)
    routing = merge(base, broad, eligible)
    candidates = dict(base, **{k: broad[k[len(PREFIX):]] for k in routing["added"]})
    assert len(candidates) == len(base)+len(routing["added"])
    choices = {}
    for key, row in candidates.items():
        signal = row["time"]-o.FIVE
        choice = m.rule.clock.prior.pick(signal-1, closed)
        assert choice is None or choice["closed"] < signal
        choices[key] = not choice or row["symbol"] != choice["symbol"]
    kept = {k: candidates[k]["time"] for k in choices if choices[k]}
    archive = history["periods"]["recent"]
    checks = dict(qualify=differences(eligible, archive["proof"]),
                  kept=differences(kept, {k: v["quote"] for k, v in prefix["proof"].items()}))
    for name in ("aliases", "copies", "added"):
        a, b = routing[name], archive[name]
        if name == "added":
            a, b = dict.fromkeys(a), dict.fromkeys(b)
        checks[name] = differences(a, b)
    failures = []
    for s, items in packets.items():
        for v in items:
            saved = [r for r in history["daily"]["watch"][s] if v["first"] <= r["t"] <= v["day"]]
            if saved != v["observed"]:
                failures.append([s, v["day"]])
    funded = set(prefix["funded"])
    return dict(decisions=decisions, eligible=eligible, routing=routing, choices=choices,
                counts=dict(Counter(v["reason"] for v in decisions.values())), checks=checks,
                packet_mismatches=failures, missing_funded=sorted(funded-kept.keys()),
                funded_relay=sorted(funded.intersection(kept, routing["added"])))


def main(root):
    target = root/"okx26-mac-v6-daily-routing.json.gz"
    if target.exists():
        raise FileExistsError(target)
    build, fw, _ = o.load_adapter()
    daily = p.archive(watch.SOURCE, watch.native.DIGEST)
    history = p.archive(ref.weeks.SOURCE, ref.weeks.SHA)
    assert history["daily"]["code"] == o.sha(Path(watch.__file__))
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(max_workers=2) as pool:
        folder = Path(tmp)
        subprocess.run([Path.home()/".local/bin/nautilus-python", "-m", MODULE, "--inputs", folder], check=True)
        payload = json.loads((folder/"candidates.json").read_bytes())
        jobs = questions(payload["broad"])
        print(len(payload["broad"]), "broad", sum(map(len, jobs.values())), "symbol days", flush=True)
        exe = ref.compile_observer(build, folder/"daily", watch.source(), history["daily"]["bridge"],
                                   daily["native"])
        packets = {}
        for s, values in pool.map(lambda j: observe(exe, fw, daily, j), jobs.items()):
            packets[s] = values
            print(s, len(values), sum(map(len, packets.values())), flush=True)
    fixed = p.archive(m.rule.clock.SOURCE, m.rule.clock.SHA)
    closed = {k: (end, fixed["periods"][k]["contributions"])
              for k, (_, end) in m.rule.source.WINDOWS.items() if k != "recent"}
    prefix = p.archive(gap.PREFIX, gap.DIGEST)
    assert not prefix["failures"] and prefix["window"] == payload["window"] == history["windows"]["recent"]
    result = compare(payload, packets, history, closed, prefix)
    files = [__file__, ref.__file__, day.__file__, day.old.__file__, day.BRIDGE, watch.__file__,
             watch.prior.__file__, m.rule.clock.prior.__file__, fw.__file__, native.radar.__file__]
    result.update(window=payload["window"], versions=payload["versions"], base=sorted(payload["base"]),
                  inputs=[*payload["inputs"], watch.native.DIGEST, ref.weeks.SHA, m.rule.clock.SHA, gap.DIGEST],
                  sources={q.name: o.sha(q) for q in map(Path, files)}, packets=packets,
                  native=daily["native"], swift_version=subprocess.check_output(["swiftc", "--version"], text=True))
    print(result["counts"], result["checks"], len(result["packet_mismatches"]), flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--inputs"]:
        inputs(Path(sys.argv[2]))
    else:
        main(Path(sys.argv[1]))
