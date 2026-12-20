"""Recover the exact queue effects of the two archived Mac support masks.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_support_seats <directory>
Compare release-only occupancy to the original interval ledger. Budget
refusals are inherited from audited accounts, never inferred as signals.
No returns, ticket, funding amount or reservation decisions are changed.
"""
from math import isclose
from pathlib import Path
import subprocess
import sys
import tempfile

from . import mac_v6_support_grid as panel
from . import mac_v6_virtual_priority as priority

m, h, warm = panel.m, panel.h, panel.warm
coverage, seat = warm.past.coverage, m.policy.shadow.seat


def queue(events, declined):
    """Only prior releases and current quote fields are visible at each step."""
    occupied, out = {}, {}
    for e in events:
        k, s = e["event"], e["symbol"]
        if not e["kind"]:
            if occupied.get(s) == k:
                del occupied[s]
            continue
        assert k not in out
        if s in occupied:
            state = "symbol"
        elif len(occupied) == 2:
            state = "capacity"
        elif not e["payer"]:
            state = "virtual"
        else:
            state = "budget" if k in declined else "funded"
        out[k] = dict(status=state, held=list(occupied.values()))
        if state in ("virtual", "funded"):
            occupied[s] = k
    return out


def recover(records, accounts, exe):
    rows = [dict(event=k, i=v["time"], last=v["final"], score=v["score"], symbol=v["symbol"],
                 payer=v["payer"]) for k, v in records.items()]
    events = priority.stream(rows)
    result = {}
    for k, account in accounts.items():
        assert account["slots"] == 2
        reference = coverage.reconstruct(records, account)
        declined = {s for s, t in reference.items() if t["status"] == "budget"}
        assert queue(events, declined) == reference
        prefix = events[:len(events)//2]
        seen = {e["event"] for e in prefix if e["kind"]}
        assert queue(prefix, declined & seen) == {s: reference[s] for s in seen}
        states = {s: "risk" if s in declined else t["status"] for s, t in reference.items()}
        m.src.check_seats(rows, states, 2, exe)
        for order in account["orders"]:
            reference[order["event"]]["risk_fraction"] = order["risk"]/order["equity"]
        result[k] = reference
    return result


def compare(left, right, keys):
    """Keep absent quotes distinct from state changes and different funding amounts."""
    observations = dict(shared=0, funded=0, absent=[], changed={}, owners={}, risk={})
    for k in sorted(keys):
        a, b = left.get(k), right.get(k)
        if a is None or b is None:
            if a != b:
                observations["absent"].append(k)
            continue
        observations["shared"] += 1
        if a["status"] != b["status"]:
            observations["changed"][k] = [a["status"], b["status"]]
        if a["held"] != b["held"]:
            observations["owners"][k] = [a["held"], b["held"]]
        if a["status"] == b["status"] == "funded":
            observations["funded"] += 1
            x, y = a["risk_fraction"], b["risk_fraction"]
            if not isclose(x, y, rel_tol=1.e-10, abs_tol=1.e-12):
                observations["risk"][k] = [x, y]
    return observations


def main(root):
    target = root/"okx26-mac-v6-support-seats.json.gz"
    if target.exists():
        raise FileExistsError(target)
    full = m.p.archive(panel.SOURCE, panel.SHA)
    cold = m.p.archive(warm.SOURCE, warm.SHA)
    raw = m.p.archive(warm.past.SOURCE, warm.past.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(result[k] == full[k] == cold[k] == raw[k] for k in ("risk", "costs", "versions"))
    assert full["swift_version"] == subprocess.check_output(["swiftc", "--version"], text=True)
    sources = dict(full["sources"])
    for f in map(Path, (__file__, warm.__file__, priority.__file__, coverage.__file__, seat.__file__,
                        seat.RULE, m.src.__file__)):
        assert sources.setdefault(f.name, m.o.sha(f)) == m.o.sha(f)
    result.update({k: full[k] for k in ("windows", "keys", "locked", "common", "runtime", "swift_version")})
    result.update(inputs=[*full["inputs"], panel.SHA], sources=sources, overlap={})
    with tempfile.TemporaryDirectory() as tmp:
        exe = seat.build(Path(tmp))
        for n in h.NAMES:
            if n == h.prior.NAME:
                _, (book, _, grid, _, _) = h.prior.source.earlier()
            else:
                original, _, broad, _, grid = start(n)
                book = m.policy.weeks.recover(original, broad, daily["periods"][n]["added"])
            records = raw["periods"][n]["records"]
            tickets = m.rule.source.pc.subset(book, set(records))["tickets"]
            output = result["periods"][n] = {}
            for label, items in m.chain.cc.groups(tickets):
                rows = {}
                for t in items:
                    k = t["event"]
                    r = records[k]
                    assert r["symbol"] == t["symbol"] and r["score"] == t["score"]
                    assert t["time"] == grid[t["i"]] and t["last"] == max(v["j"] for v in t["legs"])
                    rows[k] = dict(r, i=t["i"], time=t["time"], final=int(grid[t["last"]]), net=t["net_r"])
                    if label in ("all", "matched"):
                        assert all(rows[k][f] == r[f] for f in ("i", "time", "final"))
                        assert isclose(t["net_r"], r["net"], abs_tol=1.e-9)
                assert len(rows) == len(items)
                groups = {}
                for mode, archive in (("cold", cold), ("warm", full)):
                    subset = {k: v for k, v in rows.items() if archive["selection"][n]["proof"][k]["keep"]}
                    data = archive["periods"][n][label]
                    assert len(subset) == data["kept"]
                    groups[mode] = recover(subset, data["accounts"], exe)
                diffs = {k: compare(groups["cold"][k], groups["warm"][k], rows) for k in result["keys"]}
                output[label] = dict(groups, comparison=diffs)
            assert set(output) == set(h.CLOCKS)
            print(n, len(output["all"]["comparison"][result["locked"]]["changed"]), flush=True)
    left, right = (result["periods"][n]["all"] for n in ("primary", "recent"))
    for mode in ("cold", "warm"):
        result["overlap"][mode] = {k: compare(left[mode][k], right[mode][k], result["common"])
                                   for k in result["keys"]}
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
