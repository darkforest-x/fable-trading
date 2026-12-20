"""Withhold non-paying additions only from the archived Mac ratio-break experiment.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_relative_paid <directory>
Only prior settled funding and the original invitation at confirmation can
affect admission. Displacement witnesses are generated after all replays.
"""
from collections import Counter
import gzip
import json
from math import fsum, isclose
from pathlib import Path
import subprocess
import sys
import tempfile

from . import mac_v6_cross_prefix as identity
from . import mac_v6_relative_break as rule
from . import mac_v6_week_cross_paid as paid

m, core = rule.m, rule.core
SOURCE = m.p.ROOT/"exp-spike-mac-v6-relative-break-okx26-20261220-v1"/"okx26-mac-v6-relative-break.json.gz"
SHA = "8b34110a97336c98c172790bd0b5a1a5c99959db299919359ab58d8d09981070"


def observe_payment(inputs, archived, exe):
    """Read only the quote-independent invitation and strict prior settlement fields."""
    book, gates = inputs[1], inputs[5]
    eligible = m.policy.shadow.labels(book, gates)
    evidence = archived["evidence"]
    records = paid.filter_invites(evidence, gates, eligible)
    active = [k for k, r in records.items() if r["cross"]]
    assert len(active) == archived["invited"]
    messages = [{f: gates[k][f] for f in ("side", "signal", "settlement", "rate")} for k in active]
    for length in (len(active)//2, len(active)):
        raw = json.dumps(messages[:length], allow_nan=False).encode()
        flags = json.loads(subprocess.check_output([exe], input=raw))
        assert flags == [records[k]["supplement"] for k in active[:length]]
    return records, dict(archived["detail"], offered=len(active),
                         withheld=sum(k not in eligible for k in active))


def survivors(old, new, removed):
    """Retain the exact arrival priority on every clock, not just matching counts."""
    active = [k for k in old["states"] if k not in removed]
    assert active == list(new["states"])
    assert not any(t["event"] in removed for t in old["orders"]+new["orders"])
    assert all(old["states"][k] in ("capacity", "symbol", "virtual")
               for k in removed.intersection(old["states"]))
    assert all(s != "virtual" or not k.startswith(rule.PREFIX) for k, s in new["states"].items())


def incumbents(ledger, states, examine):
    """Diagnostic only. Split pre-batch seats from earlier same-batch offers."""
    def source(k):
        if k.startswith(rule.PREFIX):
            return ledger["broad"][k.removeprefix(rule.PREFIX)]
        return ledger["calendar"][k]

    def priority(k):
        row = source(k)
        return row["contract"][1], -row["score"], k

    assert list(states) == sorted(states, key=priority)
    held, witness = {}, {}
    for k, status in states.items():
        row = source(k)
        sym, at = row["contract"][:2]
        held = {s: v for s, v in held.items() if v["final"] > at}
        blocked = "symbol" if sym in held else "capacity" if len(held) == 2 else None
        assert blocked == (status if status in ("symbol", "capacity") else None)
        if k in examine:
            ordered = list(held.values())
            earlier = [v for v in ordered if v["time"] < at]
            tag = ("not_full" if len(earlier) < 2 else
                   "new_virtual" if any(v["role"] == "new_virtual" for v in earlier) else
                   "standing_virtual" if any(v["role"] == "standing_virtual" for v in earlier)
                   else "funded_only")
            witness[k] = dict(time=at, status=status, strict=tag, held=ordered)
        if status in ("funded", "virtual"):
            assert not blocked and row["final"] > at
            role = "funded" if status == "funded" else (
                "new_virtual" if k.startswith(rule.PREFIX) else "standing_virtual")
            held[sym] = dict(event=k, time=at, final=row["final"], role=role)
    assert witness.keys() == examine
    return witness


def reconcile(before, after, ledger):
    """Partition old calendar losses by occupation, then separately measure actual recovery."""
    full = before["chronological"]
    filtered = after["chronological"]
    previous = {t["event"] for t in full["orders"]}
    net = {t["event"]: t["net"] for t in filtered["orders"]}
    base = {k for k, v in ledger["calendar"].items() if "4/8@2x7" in v["funded"]}
    displaced = base-previous
    assert displaced == set(before["delta"]["removed"])
    assert base-net.keys() == set(after["delta"]["removed"])
    old = incumbents(ledger, full["states"], displaced)
    now = incumbents(ledger, filtered["states"], displaced)
    rows = {}
    for key in sorted(displaced):
        assert (key in net) == (now[key]["status"] == "funded")
        rows[key] = dict(old=old[key], new=now[key], restored=key in net, new_net=net.get(key))
    groups = {}
    for tag in ("new_virtual", "standing_virtual", "funded_only", "not_full"):
        part = [r for r in rows.values() if r["old"]["strict"] == tag]
        amounts = [r["new_net"] for r in part if r["restored"]]
        groups[tag] = dict(n=len(part), restored=len(amounts), win=sum(x > 0 for x in amounts),
                           net=fsum(amounts))
    assert sum(v["n"] for v in groups.values()) == len(displaced)
    return dict(events=rows, groups=groups, newly_displaced=sorted((base & previous)-net.keys()),
                states=dict(Counter(v["old"]["status"] for v in rows.values())))


def main(root):
    target = root/"okx26-mac-v6-relative-paid.json.gz"
    if target.exists():
        raise FileExistsError(target)
    original = m.p.archive(SOURCE, SHA)
    by_start = {v[0]: k for k, v in original["windows"].items()}
    assert len(by_start) == len(original["windows"]) == 6
    assert original["locked"] == "4/8@2x7"
    assert original["sources"][Path(rule.__file__).name] == m.o.sha(Path(rule.__file__))

    def observe(inputs, bars, exe):
        # core.generate rechecks the complete window market digests upstream.
        n = by_start[int(inputs[3][288])]
        return observe_payment(inputs, original["invitations"][n], exe)

    paths = [__file__, rule.__file__, rule.RULE, paid.__file__, paid.payer.__file__, paid.payer.RULE,
             identity.__file__]
    with tempfile.TemporaryDirectory() as tmp:
        partial = Path(tmp)/"partial.gz"
        core.generate(partial, rule.PREFIX, paid.payer.build, observe, paths)
        result = json.loads(gzip.decompress(partial.read_bytes()))
    for field in ("versions", "risk", "costs", "locked", "windows", "stress_bars", "swift_version"):
        assert original[field] == result[field]
    assert all(result["sources"][k] == v for k, v in original["sources"].items())
    indexed = m.p.archive(identity.IDENTITY, identity.DIGEST)
    assert indexed["windows"] == result["windows"]
    result["inputs"].extend([SHA, identity.DIGEST])
    result["displaced"] = {}
    for n, invite in result["invitations"].items():
        removed = set(paid.same_supply(original["invitations"][n], invite))
        invite["withheld_ranked"] = sorted(removed)
        for label, row in result["periods"][n].items():
            ref = original["periods"][n][label]
            assert all(row[k] == ref[k] for k in ("base_end", "base_dd", "base_audit"))
            before, after = ref["chronological"], row["chronological"]
            survivors(before, after, removed)
            row["prior"] = {k: before[k] for k in ("win", "trades", "end", "max_dd", "components", "direct")}
            row["movement"] = core.week.prior.movement(before, after)
            assert isclose(fsum(q["net"] for q in after["orders"])+1000, after["end"], abs_tol=1.e-6)
        result["displaced"][n] = reconcile(original["periods"][n]["all"], result["periods"][n]["all"],
                                            indexed["periods"][n])
    with target.open("xb") as output:
        output.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
