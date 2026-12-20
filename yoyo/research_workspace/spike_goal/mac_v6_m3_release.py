"""Supplement the two-seat calendar on a closed opposite-to-neutral M3 transition.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_m3_release <directory>
M3 is context only. Each invitation must already have native executable terms,
signed leg receipts and the original control membership in the broad book.
"""
from math import fsum
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_virtual_ceiling as ref
from . import mac_watch_veto as archive

m, priority, cover = ref.m, ref.priority, ref.cover
watch, cloud = archive.prior, archive.cloud
PREFIX = "M3Release/"
Q = m.o.QUARTER


def released(q, states):
    """Read same-week M15 votes at signal close and one completed cell earlier.

    Only cells after the Monday box closes are present in states. A missing
    clock or a single observation cannot demonstrate a change in direction.
    """
    side, ready, signal = q["direction"], q["ready"], q["signal"]
    assert side in (-1, 1)
    if q["clock"] is None:
        assert signal < ready+Q and q["vote"] == "."
        return None, False
    count = (signal-ready)//Q
    assert 1 <= count <= len(states) and q["clock"] == ready+count*Q
    assert states[count-1] == q["vote"] and q["vote"] in (".", "+", "-")
    if count == 1:
        return None, False
    prior = states[count-2]
    assert prior in (".", "+", "-")
    return prior, q["vote"] == "." and prior == ("-" if side == 1 else "+")


def select(name, book, market, grid, feed, previous, exe):
    """Check both snapshots against the archived packet and the existing Swift M3 observer."""
    proof = watch.signals(name, book, market, grid, feed, exe)
    assert proof == previous
    earlier, result, covered = {}, {}, 0
    for key, q in proof.items():
        symbol, at = q["symbol"], q["signal"]
        sequence = ""
        if q["clock"] is not None:
            week = cloud.pace.week_window(at)
            packet = feed["packets"][feed["windows"][name][week["week"]]]
            assert packet["start"] == week["start"] and q["clock"] <= packet["cutoff"]
            sequence = packet["states"][symbol]
        prior, accept = released(q, sequence)
        if prior is not None:
            k = q["clock"]-Q
            old = cloud.query(name, feed, symbol, q["direction"], k)
            assert old["clock"] == k and old["vote"] == prior and old["ready"] == q["ready"]
            assert released(q, sequence[:(q["clock"]-q["ready"])//Q]) == (prior, accept)
            earlier[key] = old
            covered += 1
        result[key] = dict(q, previous=prior, supplement=accept)
    votes = cloud.old.invoke(exe, list(earlier.values()))
    assert len(votes) == len(earlier)
    for (key, q), ok in zip(earlier.items(), votes):
        v = proof[key]
        assert ok == cloud.check(q, v["symbol"], market, grid)
        assert result[key]["supplement"] == (not ok and v["vote"] == ".")
    assert covered == len(votes)
    return result


def account(items, eligible, grid, market, folder, bars, stress=False):
    rows, tape = m.src.pack_rows(items, eligible, market, grid)
    nav, nominal, fills, states = ref.ceiling.run(rows, tape, len(grid))
    summary = m.metrics(rows, nav, nominal, fills, states, 2, 7)
    assert not summary["insolvent"]
    if stress:
        return summary
    index = {t["event"]: t for t in items}
    summary["orders"] = [dict(v, net=v["risk"]*index[v["event"]]["net_r"]) for v in fills]
    summary["audit"] = m.audit(rows, tape, grid, "2x7", fills, folder/"risk", folder/"seat", "4/8")
    summary["states"] = states
    if bars is not None:
        lookup = {k: dict(t, release=[leg["j"] for leg in t["legs"]]) for k, t in index.items()}
        summary["intrabar"] = m.intrabar(nav, fills, lookup, bars)
        assert summary["intrabar"]["wick_dd"] >= summary["max_dd"]-1e-9
    return summary


def compare(groups, labels, decisions, eligible, added, alt, grid, market, folder, bars, old):
    accounts = {}
    for label, items in groups.items():
        original = [t for t in items if t["event"] not in added]
        prior = old[label]
        core = [dict(t, payer=t["event"] in eligible) for t in original]
        assert priority.stream(core) == prior["events"]
        base = account(original, eligible, grid, market, folder, None)
        cover.check_original(base, prior["base"], prior["base"]["orders"])
        new = account(items, eligible, grid, market, folder, bars if label == "all" else None)
        delta = priority.movement(base, new)
        direct = [t for t in new["orders"] if t["event"] in added]
        delta.update(direct=len(direct), direct_net=fsum(t["net"] for t in direct),
                     direct_wins=sum(t["net"] > 0 for t in direct))
        adverse = m.chain.cap.downside(items, alt)
        changed = [a["event"] for a, b in zip(items, adverse) if a is not b]
        pressure = account(adverse, eligible, grid, market, folder, None, True) if changed else new
        stress = {k: pressure[k] for k in ("end", "max_dd", "trades")}
        accounts[label] = dict(base=base, supplemented=new, movement=delta,
                               stress=stress, changed=changed, candidates=len(items))
    return dict(accounts=accounts, added={k: dict(decisions[k], payer=k in eligible,
                settlement=labels[k]["settlement"], rate=labels[k]["rate"]) for k in sorted(added)})


def evaluate(name, inputs, daily, labels, gates, closed, feed, previous, old, folder, obs, exe, bars):
    evidence = select(name, inputs[2], inputs[3], inputs[4], feed, previous, exe)
    return supplement(inputs, daily, labels, gates, closed, old, folder, obs, bars, evidence, PREFIX)


def supplement(inputs, daily, labels, gates, closed, old, folder, obs, bars, evidence, prefix):
    """Route only named additions. Preserve the original ledger and its frozen funding gates."""
    raw, _, broad, market, grid = inputs
    base = m.policy.weeks.recover(raw, broad, daily["added"])
    m.policy.shadow.labels(base, labels)
    m.policy.shadow.labels(broad, gates)
    ids = {k for k, q in evidence.items() if q["supplement"]}
    full, route = m.rule.source.audit.append(base, broad, ids, prefix)
    added = set(route["added"])
    extra = {}
    for key in sorted(added):
        parent = key.removeprefix(prefix)
        assert key.startswith(prefix) and parent in ids and key not in labels
        assert evidence[parent]["signal"] == gates[parent]["signal"]
        extra[key] = gates[parent]
    labels = {**labels, **extra}
    payer = m.policy.shadow.labels(full, labels)
    decisions = m.rule.clock.select(labels, closed, obs)
    keep = {k for k, v in decisions.items() if v["allowed"]}
    selected = m.rule.source.pc.subset(full, keep)
    alt = {m.chain.cap.key(t): t for t in selected["alternative"]}
    groups = dict(m.chain.cc.groups(selected["tickets"]))
    m.rule.source.early.paired(groups)
    eligible = keep & payer
    m.rule.source.early.paired({k: [t for t in ts if t["event"] in eligible] for k, ts in groups.items()})
    result = compare(groups, labels, decisions, eligible, added, alt, grid, market, folder, bars, old)
    result.update(evidence=evidence, triggered=len(ids), full=len(evidence), route=route,
                  eligible=len(eligible), ranked=len(keep), new_eligible=len(eligible & added))
    return result


def main(root):
    target = root/"okx26-mac-v6-m3-release.json.gz"
    if target.exists():
        raise FileExistsError(target)
    old = m.p.archive(ref.REFERENCE, ref.DIGEST)
    previous = m.p.archive(archive.SOURCE, archive.SHA)
    fixed = m.p.archive(m.rule.clock.SOURCE, m.rule.clock.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    base = m.p.archive(m.frozen.extra.frozen.SOURCE, m.frozen.extra.frozen.SHA)
    gates = m.p.archive(m.policy.shadow.SOURCE, m.policy.shadow.SHA)
    feed = m.p.archive(cloud.old.old.BASE/"okx26-peer-cloud.json.gz", cloud.old.old.VOTES)
    assert feed["native"]["engines"] == cloud.pace.radar.ENGINES
    result, start = m.policy.weeks.watch.prior.baseline()
    for doc in (old, previous, fixed, daily, base, gates):
        assert all(result[k] == doc[k] for k in ("risk", "versions", "costs"))
    assert old["locked"] == ref.ceiling.LOCKED == "4/8@2x7"
    assert {k: tuple(v) for k, v in old["windows"].items()} == m.chain.WINDOWS
    sources = dict(old["sources"])
    for k, value in previous["sources"].items():
        assert sources.setdefault(k, value) == value
    for path in map(Path, [cloud.__file__, watch.__file__, cloud.RULE, m.rule.source.audit.__file__,
                           priority.__file__, m.__file__, m.src.__file__, m.c.__file__, m.RULE, m.rule.clock.RULE]):
        assert sources[path.name] == m.o.sha(path)
    sources[Path(__file__).name] = m.o.sha(Path(__file__))
    result.update(locked=old["locked"], windows=old["windows"], sources=sources,
                  inputs=list(dict.fromkeys([*old["inputs"], ref.DIGEST, archive.SHA, m.rule.clock.SHA,
                               m.policy.weeks.SHA, m.frozen.extra.frozen.SHA, m.policy.shadow.SHA, cloud.old.old.VOTES])),
                  stress_bars=old["stress_bars"], periods={},
                  swift_version=subprocess.check_output(["swiftc", "--version"], text=True))
    closed = {k: (end, fixed["periods"][k]["contributions"])
              for k, (_, end) in m.rule.source.WINDOWS.items() if k != "recent"}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        obs, exe = m.rule.clock.build(folder), cloud.build(folder)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        for name in m.EARLIER + m.LATER:
            inputs = start(name)
            assert m.ranges(inputs, folder, name) == old["stress_bars"][name]
            with np.load(folder/f"{name}-stress.npz", allow_pickle=False) as file:
                bars = dict(file)
            row = evaluate(name, inputs, daily["periods"][name], base["periods"][name]["proof"],
                           gates["periods"][name]["full"]["proof"], closed, feed, previous["periods"][name]["proof"],
                           old["periods"][name], folder, obs, exe, bars)
            result["periods"][name] = row
            a = row["accounts"]["all"]
            print(name, row["triggered"], len(row["added"]), a["movement"]["direct"],
                  round(a["supplemented"]["end"], 2), round(a["supplemented"]["max_dd"]*100, 2), flush=True)
    x, y = (result["periods"][n]["evidence"] for n in ("primary", "recent"))
    shared = [k for k in x.keys() & y.keys() if x[k]["signal"] == y[k]["signal"]]
    assert shared and all(x[k] == y[k] for k in shared)
    result["shared"] = len(shared)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
