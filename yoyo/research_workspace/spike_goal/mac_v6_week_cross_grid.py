"""Audit the fixed Mac panel on the original week-cross supplement.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_week_cross_grid <directory>
Restore every ranked offer, including non-paying additions. Use a temporal
lock before the earliest original or added signal. No new settings or exits.
"""
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_support_grid as previous
from . import mac_v6_week_cross_paid as paid

m, h, panel = previous.m, previous.h, previous.panel
cross = paid.cross
SOURCE, SHA = paid.SOURCE, paid.SHA
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_week_cross_grid"


def supply(originals, invitation):
    """Rebuild eligibility from prior labels, never from the three-half account fills."""
    proof = invitation["proof"]
    assert set(invitation["route"]["added"]) == proof.keys()
    assert not originals.keys() & proof.keys()
    extra = {k for k, v in proof.items() if v["choice"]["allowed"]}
    paid_extra = {k for k in extra if proof[k]["funding"]["keep"]}
    eligible = paid_extra | {k for k, v in originals.items() if v["payer"]}
    allowed = extra | originals.keys()
    assert len(allowed) == invitation["ranked"] and len(eligible) == invitation["eligible"]
    assert (len(extra), len(paid_extra)) == (invitation["added_ranked"], invitation["added_paid"])
    return allowed, eligible


def confirmations(original, invitation):
    """Use the union before ranking. Even an excluded addition can only tighten the cutoff."""
    added = {k: {"signal": v["funding"]["signal"]} for k, v in invitation["proof"].items()}
    assert original.keys().isdisjoint(added)
    return {"proof": {**original, **added}}


def prepare(folder, name, inputs, raw, records):
    book, broad, market, grid = inputs
    invite = raw["invitations"][name]
    allowed, eligible = supply(records, invite)
    assert [grid[288], grid[-1]] == raw["windows"][name]
    assert m.ranges((None, None, None, market, grid), folder, name) == raw["stress_bars"][name]
    ids = {k for k, row in invite["evidence"].items() if row["supplement"]}
    full, route = cross.core.shared.watch.source.audit.append(book, broad, ids, cross.PREFIX)
    assert route == invite["route"]
    selected = m.rule.source.pc.subset(full, allowed)
    groups = dict(m.chain.cc.groups(selected["tickets"]))
    h.prior.early.paired(groups)
    h.prior.early.paired({l: [t for t in ts if t["event"] in eligible] for l, ts in groups.items()})
    alt = {m.chain.cap.key(t): t for t in selected["alternative"]}
    packed, arrays = {}, dict(grid=grid)
    for label, group in groups.items():
        ref = raw["periods"][name][label]
        assert not ref["changed"] and len(group) == ref["ranked"]
        ids = {t["event"] for t in group}
        assert len(group) == len(ids) and ids == ref["chronological"]["states"].keys()
        assert {k for k, s in ref["chronological"]["states"].items() if s == "funded"} <= eligible
        assert all(x is y for x, y in zip(group, m.chain.cap.downside(group, alt), strict=True))
        rows, arrays[label] = m.src.pack_rows(group, eligible, market, grid)
        legs = {t["event"]: dict(i=t["i"], symbol=t["symbol"], side=t["side"],
                                 release=[leg["j"] for leg in t["legs"]]) for t in group}
        packed[label] = dict(rows=rows, legs=legs)
    (folder/f"{name}.gz").write_bytes(m.c.pack(packed))
    np.savez(folder/f"{name}.npz", **arrays)


def evaluate(folder, name):
    import pandas as pd
    import vectorbt as vbt

    ref = m.p.archive(SOURCE, SHA)
    runtime = [sys.version.split()[0], vbt.__version__, np.__version__, pd.__version__]
    assert runtime == json.loads((folder/"runtime.json").read_text())
    groups = json.loads(gzip.decompress((folder/f"{name}.gz").read_bytes()))
    output = {}
    with np.load(folder/f"{name}.npz", allow_pickle=False) as paths:
        for label in h.CLOCKS:
            known = {ref["locked"]: ref["periods"][name][label]["chronological"]}
            stats, new = h.extend(groups[label]["rows"], paths[label], paths["grid"], known)
            assert len(new) == 799 and not new.keys() & known.keys()
            for key, fills in new.items():
                stats[key]["fills_sha"] = panel.digest(fills)
            output[label] = stats
            print(name, label, len(new), flush=True)
            del new
    (folder/f"{name}-results.gz").write_bytes(m.c.pack(output))


def main(root):
    target = root/"okx26-mac-v6-week-cross-grid.json.gz"
    if target.exists():
        raise FileExistsError(target)
    cached = m.p.archive(SOURCE, SHA)
    past = previous.warm.past
    coverage = m.p.archive(past.SOURCE, past.SHA)
    old = m.p.archive(panel.ORIGINAL, panel.DIGEST)
    scan = m.p.archive(h.verify.FILE, h.verify.DIGEST)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    base = m.frozen.extra.frozen
    ref = m.p.archive(base.SOURCE, base.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert cached["windows"] == old["windows"] == coverage["windows"]
    assert old["inherited"] == h.verify.DIGEST and coverage["runtime"] == old["runtime"] == scan["runtime"]
    assert all(result[k] == cached[k] == old[k] for k in ("risk", "versions", "costs"))
    assert result["risk"] == scan["reference_risk"] and tuple(scan["slots"]) == m.src.LIMITS
    assert scan["eighths"] == m.EIGHTHS and tuple(scan["scales"]) == m.SCALES and len(h.grid_keys()) == 800
    assert old["target"] == m.TARGET and old["max_dd"] == m.src.MAX_DD
    assert cached["swift_version"] == subprocess.check_output(["swiftc", "--version"], text=True)
    originals = {**old["periods"], **scan["periods"]}
    assert h.folds(originals, old["windows"], ref["periods"]) == old["folds"]
    assert all(h.report(originals, l) == old["hindsight"][l] for l in h.CLOCKS)
    sources = dict(cached["sources"])
    for path in map(Path, (__file__, previous.__file__, panel.__file__, h.__file__, paid.__file__,
                           cross.__file__, cross.RULE, m.__file__, m.RULE, m.c.__file__, m.src.__file__)):
        assert sources.setdefault(path.name, m.o.sha(path)) == m.o.sha(path)
    result.update({k: cached[k] for k in ("windows", "swift_version", "stress_bars")})
    result.update(sources=sources, inputs=list(dict.fromkeys([*cached["inputs"], SHA, panel.DIGEST,
                  h.verify.DIGEST, base.SHA, m.policy.weeks.SHA, past.SHA])), reused=[cached["locked"]],
                  runtime=old["runtime"], max_dd=m.src.MAX_DD, target=m.TARGET, changes={}, verified={})
    signals = {n: confirmations(ref["periods"][n]["proof"], cached["invitations"][n]) for n in h.NAMES[3:]}
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(max_workers=2) as pool:
        folder = Path(tmp)
        (folder/"runtime.json").write_text(json.dumps(old["runtime"]))
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        jobs = {}
        for name in h.NAMES:
            if name == h.prior.NAME:
                book, broad, market, grid, *_ = cross.core.shared.earliest(folder)
            else:
                raw, _, broad, market, grid = start(name)
                book = m.policy.weeks.recover(raw, broad, daily["periods"][name]["added"])
            prepare(folder, name, (book, broad, market, grid), cached, coverage["periods"][name]["records"])
            print("prepared", name, flush=True)
            jobs[name] = pool.submit(subprocess.run, [m.src.VBT, "-m", MODULE, "--window", folder, name], check=True)
        periods = result["periods"]
        for name, job in jobs.items():
            job.result()
            outcome = json.loads(gzip.decompress((folder/f"{name}-results.gz").read_bytes()))
            periods[name] = outcome
            result["changes"][name] = {l: panel.difference(originals[name][l], outcome[l]) for l in h.CLOCKS}
        result["folds"] = h.folds(periods, result["windows"], signals)
        result["hindsight"] = {label: h.report(periods, label) for label in h.CLOCKS}
        result["blockers"] = previous.blockers(periods, result["changes"]["recent"]["all"]["passed"])
        keys = panel.wanted(old["folds"], result["folds"], result["changes"], result["hindsight"]["all"])
        print("audit", keys, flush=True)
        for name in h.NAMES:
            result["verified"][name] = panel.verify(folder, name, keys, periods[name])
            print("verified", name, flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    if sys.argv[1] == "--window":
        evaluate(Path(sys.argv[2]), sys.argv[3])
    else:
        main(Path(sys.argv[1]))
