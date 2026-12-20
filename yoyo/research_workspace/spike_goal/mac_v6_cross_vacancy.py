"""Leave the last free seat to standing Mac plans when adding weekly crosses.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_cross_vacancy <directory>
Only current quotes and published last-leg releases are passed to the observer.
Use signed native records and require agreement with the actual budget decisions.
"""
import gzip
import json
from math import isclose
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_week_cross_grid as calendar
from . import mac_v6_virtual_priority as priority

m, h, cross = calendar.m, calendar.h, calendar.cross
RULE = m.RULE.with_name("MacCrossVacancy.swift")


def build(folder):
    exe = folder/"vacancy"
    subprocess.run(["swiftc", "-O", "-parse-as-library", RULE, "-o", exe], check=True)
    return exe


def decide(events):
    """Every quote retains native priority. A blocked addition cannot reserve a seat."""
    occupied, decisions = {}, []
    for e in events:
        k, s = e["event"], e["symbol"]
        if e["kind"] == 0:
            if occupied.get(s) == k:
                del occupied[s]
            continue
        assert e["kind"] == 1
        held = list(occupied.values())
        if k.startswith(cross.PREFIX) and held:
            state = "withheld"
        elif s in occupied:
            state = "symbol"
        elif len(held) == 2:
            state = "capacity"
        else:
            state = "funded" if e["payer"] else "virtual"
            occupied[s] = k
        decisions.append(dict(event=k, held=held, status=state))
    return decisions


def verify(rows, exe):
    events = priority.stream(rows)
    decisions = decide(events)
    assert [r["event"] for r in rows] == [d["event"] for d in decisions]
    cuts = {len(events), len(events)//2}
    cuts.update(i+1 for i, e in enumerate(events) if e["kind"] and e["event"].startswith(cross.PREFIX))
    # Offset-indexed prefixes prevent a later quote in the same bar leaking into the decision.
    for end in sorted(cuts):
        prefix = events[:end]
        n = sum(e["kind"] for e in prefix)
        assert decide(prefix) == decisions[:n]
    for end in (len(events)//2, len(events)):
        prefix = events[:end]
        actual = json.loads(subprocess.check_output([exe], input=json.dumps(prefix, allow_nan=False).encode()))
        assert actual == [x["status"] for x in decisions[:sum(e["kind"] for e in prefix)]]
    return decisions, len(cuts)


def account(rows, tape, grid, legs, bars):
    nav, nominal, fills, states = m.weights(rows, tape, len(grid), 2, 7, variant="4/8")
    result = m.metrics(rows, nav, nominal, fills, states, 2, 7)
    assert not result["insolvent"] and "budget" not in result["status"]
    index = {r["event"]: r for r in rows}
    result["orders"] = [dict(v, net=v["risk"]*index[v["event"]]["pnl"]["net"]) for v in fills]
    result["states"] = states
    result["intrabar"] = m.intrabar(nav, fills, legs, bars)
    assert result["intrabar"]["wick_dd"] >= result["max_dd"]-1.e-9
    return result, fills


def compare(spec, tape, grid, bars, folder, exe, ref, original):
    rows, legs = spec["rows"], spec["legs"]
    extra = {r["event"] for r in rows if r["event"].startswith(cross.PREFIX)}
    assert len(rows) == ref["ranked"] and len(rows)-len(extra) == ref["before"]
    assert not ref["changed"]
    decisions, cuts = verify(rows, exe)
    kept = {d["event"]: d["status"] for d in decisions if d["status"] != "withheld"}
    remaining = [r for r in rows if r["event"] in kept]
    assert extra >= legs.keys()-kept.keys()
    actual, fills = account(remaining, tape, grid, legs, bars)
    assert actual["states"] == kept
    actual["audit"] = m.audit(remaining, tape, grid, "2x7", fills, folder/"risk", folder/"seat", "4/8")
    actual["direct"] = cross.core.shared.direct(actual, extra)
    actual["passed"] = cross.core.week.qualified(actual)
    actual["stress_passed"] = cross.core.week.qualified(actual, stress=True)
    before = ref["chronological"]
    for expected, selected in ((before, rows), (original, [r for r in rows if r["event"] not in extra])):
        check, _ = account(selected, tape, grid, legs, bars)
        cross.core.week.check_full(check, expected, expected["orders"])
        if "states" in expected:
            assert check["states"] == expected["states"]
    assert isclose(original["end"], ref["base_end"]) and isclose(original["max_dd"], ref["base_dd"])
    return dict(chronological=actual, decisions=decisions, prefixes=cuts, ranked=len(rows), added=len(extra),
                admitted=len(extra & kept.keys()), extra_paid=sum(r["payer"] for r in rows if r["event"] in extra),
                change=priority.movement(before, actual), delta=priority.movement(original, actual),
                base_end=original["end"], base_dd=original["max_dd"], cross_end=before["end"], cross_dd=before["max_dd"])


def main(root):
    target = root/"okx26-mac-v6-cross-vacancy.json.gz"
    if target.exists():
        raise FileExistsError(target)
    raw = m.p.archive(calendar.SOURCE, calendar.SHA)
    past = calendar.previous.warm.past
    coverage = m.p.archive(past.SOURCE, past.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    first = m.p.archive(cross.core.history.SOURCE, cross.core.history.SHA)
    ledgers = cross.core.shared.ledgers
    old = m.p.archive(ledgers.SOURCE, ledgers.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(result[k] == raw[k] == coverage[k] == old[k] == first[k] for k in ("risk", "versions", "costs"))
    assert raw["windows"] == coverage["windows"]
    assert raw["swift_version"] == subprocess.check_output(["swiftc", "--version"], text=True)
    sources = dict(raw["sources"])
    for f in map(Path, (__file__, RULE, calendar.__file__, priority.__file__, cross.__file__,
                        cross.RULE, m.__file__, m.RULE, m.src.__file__)):
        assert sources.setdefault(f.name, m.o.sha(f)) == m.o.sha(f)
    result.update({k: raw[k] for k in ("windows", "swift_version", "stress_bars", "locked", "max_dd", "target")})
    result.update(sources=sources, inputs=list(dict.fromkeys([*raw["inputs"], calendar.SHA, past.SHA])))
    key = raw["locked"]
    assert key == "4/8@2x7"
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        exe = build(folder)
        for n in h.NAMES:
            if n == h.prior.NAME:
                book, broad, market, grid, *_ = cross.core.shared.earliest(folder)
                originals = {l: first["accounts"][l][key] for l in h.CLOCKS}
            else:
                base, _, broad, market, grid = start(n)
                book = m.policy.weeks.recover(base, broad, daily["periods"][n]["added"])
                originals = {l: old["periods"][n][l][key]["base"] for l in h.CLOCKS}
            inputs = book, broad, market, grid
            calendar.prepare(folder, n, inputs, raw, coverage["periods"][n]["records"])
            packed = json.loads(gzip.decompress((folder/f"{n}.gz").read_bytes()))
            with np.load(folder/f"{n}-stress.npz", allow_pickle=False) as arrays:
                bars = dict(arrays)
            group = result["periods"][n] = {}
            with np.load(folder/f"{n}.npz", allow_pickle=False) as arrays:
                for label in h.CLOCKS:
                    ref = raw["periods"][n][label]
                    group[label] = compare(packed[label], arrays[label], grid, bars, folder, exe, ref, originals[label])
            print(n, group["all"]["admitted"], group["all"]["chronological"]["end"], flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
