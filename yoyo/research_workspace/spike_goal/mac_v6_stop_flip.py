"""Add native opposite quotes at the first confirmation after a clean full stop.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_stop_flip <directory>
Only the signal close and prior finalized shadow observations enter the rule.
Simultaneous receipts publish after queries. No tuning or new matching.
"""
from bisect import bisect_left
from collections import Counter, defaultdict
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_m3_supply as shared

m, gate, history, week = shared.m, shared.gate, shared.history, shared.week
RULE = m.RULE.with_name("MacStopFlip.swift")
PREFIX = "StopFlip/"


def build(folder):
    main = folder/"main.swift"
    main.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let batches = try JSONDecoder().decode([MacStopFlip.Batch].self, from: data)
var observer = MacStopFlip()
let flags = batches.flatMap { observer.observe($0) }
FileHandle.standardOutput.write(try JSONEncoder().encode(flags))
""")
    exe = folder/"flip"
    subprocess.run(["swiftc", "-O", RULE, main, "-o", exe], check=True)
    return exe


def classify(t, low, high):
    """Use both final leg reasons and only their completed M5 bar's low and high."""
    legs = t["legs"]
    assert len(legs) == 2 and t["last"] == max(v["j"] for v in legs)
    assert sorted(v["key"].rsplit("/", 1)[-1] for v in legs) == ["0", "1"]
    assert t["side"] in (-1, 1) and 0 < low <= high
    if any(v["reason"] != 1 or v["j"] != t["last"] for v in legs):
        return "other"
    if any(v["ambiguous"] for v in legs):
        return "ambiguous"
    buy = t["side"] == 1
    if (low > t["stop"] if buy else high < t["stop"]):
        return "miss"
    if any(x and (high >= x if buy else low <= x) for x in t["targets"]):
        return "overlap"
    return "clean"


def packets(broad, grid, bars):
    """Group by NY week of the original confirmation, never by expiry or ID date."""
    queues, notices = defaultdict(dict), {}
    other = {t["event"] for t in broad["alternative"] if not t["draw"]}
    for t in broad["tickets"]:
        if t["draw"]:
            continue
        key, symbol = t["event"], t["symbol"]
        i, j = t["i"], t["last"]
        assert key not in notices and 0 < i < j <= t["end_i"] < len(grid)
        assert t["time"] == grid[i] and all(i < v["j"] <= j for v in t["legs"])
        assert all(grid[v["j"]-1] <= v["exit_time"] <= grid[v["j"]] for v in t["legs"])
        signal, final = int(grid[i-1]), int(grid[j])
        assert signal == t["time"]-m.o.FIVE
        scope = shared.cloud.pace.week_window(signal)["week"]+"/"+symbol
        low, high = map(float, bars[symbol][j, :2])
        status = classify(t, low, high)
        assert status != "clean" or key not in other
        notices[key] = dict(time=final, status=status, low=low, high=high)
        queues[signal, 0, scope][key] = t["side"]
        queues[final, 1, scope][key] = t["side"]
    batches = []
    for (at, kind, scope), group in sorted(queues.items()):
        keys = sorted(group)
        batch = dict(time=at, kind=kind, scope=scope, events=keys, sides=[group[k] for k in keys])
        if kind:
            batch["stops"] = [notices[k]["status"] == "clean" for k in keys]
        batches.append(batch)
    return batches, notices


def inspect(batches):
    """Consume the latest final batch even on a same-direction or duplicate quote."""
    proof, available, last = {}, {}, (-1, -1, "")
    for row in batches:
        at, scope = row["time"], row["scope"]
        stamp = at, row["kind"], scope
        if stamp <= last:
            raise ValueError("Out-of-order or split batch")
        last = stamp
        keys, sides = row["events"], row["sides"]
        assert len(keys) == len(sides) > 0 and set(sides) <= {-1, 1}
        previous = available.pop(scope, None)
        if row["kind"]:
            assert row["kind"] == 1 and len(row["stops"]) == len(sides)
            if all(row["stops"]) and len(set(sides)) == 1:
                available[scope] = row
            continue
        assert "stops" not in row and (previous is None or previous["time"] < at)
        for key, side in zip(keys, sides):
            assert key not in proof
            proof[key] = dict(signal=at, side=side, scope=scope,
                              prior=previous["time"] if previous else None,
                              parents=previous["events"] if previous else [],
                              supplement=bool(previous and previous["sides"][0] == -side))
    return proof


def verify(batches, exe):
    """Independently join final batches in [previous signal, signal) and clip future data."""
    proof = inspect(batches)
    times, snapshots, prior = defaultdict(list), {}, {}
    for b in batches:
        if b["kind"]:
            times[b["scope"]].append(b["time"])
            snapshots[b["scope"], b["time"]] = b
    for b in batches:
        if b["kind"]:
            continue
        s, t = b["scope"], b["time"]
        index = bisect_left(times[s], t)-1
        final = times[s][index] if index >= 0 else -1
        parents = snapshots[s, final] if final >= prior.get(s, 0) else None
        valid = bool(parents and set(parents["stops"]) == {True} and len(set(parents["sides"])) == 1)
        for k, side in zip(b["events"], b["sides"]):
            assert proof[k]["parents"] == (parents["events"] if valid else [])
            assert proof[k]["supplement"] == (valid and set(parents["sides"]) == {-side})
        prior[s] = t
    for n in (len(batches)//2, len(batches)):
        prefix = batches[:n]
        choice = {key: proof[key] for b in prefix if not b["kind"] for key in b["events"]}
        assert inspect(prefix) == choice
        data = json.dumps(prefix, allow_nan=False).encode()
        answer = json.loads(subprocess.check_output([exe], input=data))
        assert answer == [v["supplement"] for v in choice.values()]
    return proof


def compare(groups, eligible, added, alt, grid, market, folder, bars, prior):
    """Reconcile each original path before measuring supplements and displacement."""
    result = {}
    for label, items in groups.items():
        core = [t for t in items if t["event"] not in added]
        ref = prior[label]
        original = gate.account(core, eligible, grid, market, folder, bars)
        week.check_full(original, ref, ref["orders"])
        actual = gate.account(items, eligible, grid, market, folder, bars)
        actual["direct"] = shared.direct(actual, added)
        actual["passed"] = week.qualified(actual)
        actual["stress_passed"] = week.qualified(actual, stress=True)
        delta = week.prior.movement(original, actual)
        adverse = m.chain.cap.downside(items, alt)
        changed = [t["event"] for t, u in zip(items, adverse) if t is not u]
        pressure = gate.account(adverse, eligible, grid, market, folder, None, True) if changed else actual
        result[label] = dict(base_end=original["end"], base_dd=original["max_dd"], base_audit=original["audit"],
                             chronological=actual, delta=delta, before=len(core), ranked=len(items),
                             pressure={k: pressure[k] for k in ("end", "max_dd", "trades")}, changed=changed)
    return result


def supplement(inputs, folder, obs, closed, bars, prior, evidence, prefix):
    base, broad, market, grid, labels, gates, _ = inputs
    m.policy.shadow.labels(base, labels)
    m.policy.shadow.labels(broad, gates)
    assert evidence.keys() == gates.keys()
    ids = {k for k, q in evidence.items() if q["supplement"]}
    full, route = shared.watch.source.audit.append(base, broad, ids, prefix)
    added = set(route["added"])
    extra = {}
    for k in sorted(added):
        parent = k.removeprefix(prefix)
        assert k.startswith(prefix) and parent in ids and k not in labels
        assert gates[parent]["signal"] == evidence[parent]["signal"]
        extra[k] = gates[parent]
    labels = {**labels, **extra}
    payer = m.policy.shadow.labels(full, labels)
    choices = m.rule.clock.select(labels, closed, obs)
    kept = {k for k, v in choices.items() if v["allowed"]}
    eligible = kept & payer
    selected = m.rule.source.pc.subset(full, kept)
    groups = dict(m.chain.cc.groups(selected["tickets"]))
    history.prior.early.paired(groups)
    history.prior.early.paired({c: [t for t in ts if t["event"] in eligible] for c, ts in groups.items()})
    alt = {m.chain.cap.key(t): t for t in selected["alternative"]}
    result = compare(groups, eligible, added, alt, grid, market, folder, bars, prior)
    invite = dict(checked=len(evidence), invited=len(ids), route=route, ranked=len(kept),
                  eligible=len(eligible), added_ranked=len(added & kept), added_paid=len(added & eligible),
                  evidence=evidence, proof={k: dict(funding=extra[k], choice=choices[k]) for k in sorted(added)})
    return result, invite


def observe(inputs, bars, exe):
    batches, notices = packets(inputs[1], inputs[3], bars)
    evidence = verify(batches, exe)
    assert evidence.keys() == notices.keys()
    for k, row in evidence.items():
        for parent in row["parents"]:
            assert notices[parent]["time"] == row["prior"] < row["signal"] and notices[parent]["status"] == "clean"
            assert evidence[parent]["scope"] == row["scope"] and evidence[parent]["signal"] < row["prior"]
            assert row["supplement"] == (evidence[parent]["side"] == -row["side"])
    return evidence, dict(notices=notices, batches=len(batches), status=dict(Counter(q["status"] for q in notices.values())))


def generate(target, prefix, compile_rule, observe_rule, paths):
    if target.exists():
        raise FileExistsError(target)
    first = m.p.archive(history.SOURCE, history.SHA)
    old = m.p.archive(shared.ledgers.SOURCE, shared.ledgers.SHA)
    fixed = m.p.archive(m.rule.clock.SOURCE, m.rule.clock.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    base = m.p.archive(m.frozen.extra.frozen.SOURCE, m.frozen.extra.frozen.SHA)
    gates = m.p.archive(m.policy.shadow.SOURCE, m.policy.shadow.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert first["locked"] == shared.LOCKED == "4/8@2x7"
    assert all(all(result[k] == src[k] for k in ("versions", "risk", "costs"))
               for src in (first, old, fixed, daily, base, gates))
    # The newer receipt includes the disabled-by-default no_relay option.
    sources = {**old["sources"], **first["sources"]}
    result["reference_risk_digests"] = [doc["sources"]["mac_v6_risk.py"] for doc in (old, first)]
    for path in map(Path, (m.__file__, m.c.__file__, m.src.__file__, m.RULE, m.rule.clock.RULE)):
        assert sources[path.name] == m.o.sha(path)
    audit = shared.watch.source.audit
    for path in map(Path, (__file__, shared.__file__, gate.__file__, week.__file__, audit.__file__,
                           audit.funds.__file__, audit.funds.RULE, audit.payer.__file__, audit.payer.RULE,
                           shared.cloud.pace.__file__, *paths)):
        sources[path.name] = m.o.sha(path)
    result.update(windows={**first["windows"], **old["windows"]}, sources=sources, locked=shared.LOCKED,
                  inputs=list(dict.fromkeys([*first["inputs"], *old["inputs"], history.SHA, shared.ledgers.SHA,
                                             m.rule.clock.SHA, m.policy.weeks.SHA, m.frozen.extra.frozen.SHA,
                                             m.policy.shadow.SHA])), max_dd=m.src.MAX_DD, target=m.TARGET,
                  stress_bars={history.prior.NAME: first["stress_bars"], **old["stress_bars"]},
                  invitations={}, periods={}, swift_version=subprocess.check_output(["swiftc", "--version"], text=True))
    closed = {k: (end, fixed["periods"][k]["contributions"])
              for k, (_, end) in m.rule.source.WINDOWS.items() if k != "recent"}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        obs, exe = m.rule.clock.build(folder), compile_rule(folder)
        for name in history.NAMES:
            if name == history.prior.NAME:
                inputs = shared.earliest(folder)
                prior = {label: first["accounts"][label][shared.LOCKED] for label in history.CLOCKS}
            else:
                raw, _, broad, market, grid = start(name)
                book = m.policy.weeks.recover(raw, broad, daily["periods"][name]["added"])
                inputs = book, broad, market, grid, base["periods"][name]["proof"], gates["periods"][name]["full"]["proof"], None
                prior = {label: old["periods"][name][label][shared.LOCKED]["base"] for label in history.CLOCKS}
            assert m.ranges((None, None, None, inputs[2], inputs[3]), folder, name) == result["stress_bars"][name]
            with np.load(folder/f"{name}-stress.npz", allow_pickle=False) as file:
                bars = dict(file)
            evidence, detail = observe_rule(inputs, bars, exe)
            outcomes, invite = supplement(inputs, folder, obs, closed, bars, prior, evidence, prefix)
            result["invitations"][name] = dict(invite, detail=detail)
            result["periods"][name] = outcomes
            print(name, invite["added_paid"], round(outcomes["all"]["chronological"]["end"], 2), flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    generate(Path(sys.argv[1])/"okx26-mac-v6-stop-flip.json.gz", PREFIX, build, observe, [RULE])
