"""Recheck the registered 800 settings with the live opposing-plan screen.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_opposite_grid <directory>
The causal screen is regenerated on the original clock only. The paired
draws inherit its labels. Hindsight diagnostics never enter a fold.
"""
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_opposite_open as screen
from . import mac_v6_support_grid as shared

warm = screen.warm

m, h, panel = warm.m, warm.h, warm.past.panel
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_opposite_grid"
SOURCE = m.p.ROOT/"exp-spike-mac-v6-opposite-open-okx26-20261220-v1"/"okx26-mac-v6-opposite-open.json.gz"
SHA = "0d7da02c3d8fced1462ffbb8dd1ca64764b271ecfa8a817fcb9dc986b1a3e4e9"


def evaluate(folder, name):
    import pandas as pd
    import vectorbt as vbt

    cached = m.p.archive(SOURCE, SHA)
    assert cached["runtime"] == [sys.version.split()[0], vbt.__version__, np.__version__, pd.__version__]
    groups = json.loads(gzip.decompress((folder/f"{name}.gz").read_bytes()))
    refs = cached["periods"][name]
    shared.membership(cached["selection"][name], groups, refs)
    output = {}
    with np.load(folder/f"{name}.npz", allow_pickle=False) as paths:
        for label in h.CLOCKS:
            known = refs[label]["accounts"]
            assert set(known) == set(cached["keys"]) and len(known) == 3
            stats, new = h.extend(groups[label]["rows"], paths[label], paths["grid"], known)
            assert len(new) == 797 and not new.keys() & known.keys()
            for key, fills in new.items():
                stats[key]["fills_sha"] = panel.digest(fills)
            output[label] = stats
            print(name, label, len(new), flush=True)
            del new
    (folder/f"{name}-results.gz").write_bytes(m.c.pack(output))


def lock(available, windows, name, proof):
    """Select before reading this window and drop previously read overlapping windows."""
    names = sorted((k for k in available if windows[k][1] <= windows[name][0]),
                   key=lambda k: windows[k][1])[-3:]
    assert len(names) == 3 and name not in available
    first = min(t["signal"] for t in proof[name]["proof"].values())
    return h.select({k: available[k] for k in names}, windows, name, first)


def audit_keys(old, result):
    changes = result["changes"]
    keys = set(panel.wanted(old["folds"], result["folds"], changes, result["hindsight"]["all"]))
    keys.update(result["reused"])
    for group in changes.values():
        keys.update(group["matched"]["passed"])
    return sorted(keys)


def main(root):
    target = root/"okx26-mac-v6-opposite-grid.json.gz"
    if target.exists():
        raise FileExistsError(target)
    cached = m.p.archive(SOURCE, SHA)
    history = m.p.archive(screen.archive.IDENTITY, screen.archive.ID_SHA)
    coverage = m.p.archive(warm.past.SOURCE, warm.past.SHA)
    old = m.p.archive(panel.ORIGINAL, panel.DIGEST)
    scan = m.p.archive(h.verify.FILE, h.verify.DIGEST)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    base = m.frozen.extra.frozen
    ref = m.p.archive(base.SOURCE, base.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert cached["windows"] == old["windows"] == history["windows"] == coverage["windows"]
    assert old["inherited"] == h.verify.DIGEST and cached["runtime"] == old["runtime"] == scan["runtime"]
    assert all(result[k] == cached[k] == old[k] for k in ("risk", "versions", "costs"))
    assert result["risk"] == scan["reference_risk"] and tuple(scan["slots"]) == m.src.LIMITS
    assert scan["eighths"] == m.EIGHTHS and tuple(scan["scales"]) == m.SCALES and len(h.grid_keys()) == 800
    assert old["target"] == m.TARGET and old["max_dd"] == m.src.MAX_DD
    assert cached["swift_version"] == subprocess.check_output(["swiftc", "--version"], text=True)
    originals = {**old["periods"], **scan["periods"]}
    assert h.folds(originals, old["windows"], ref["periods"]) == old["folds"]
    assert all(h.report(originals, l) == old["hindsight"][l] for l in h.CLOCKS)
    sources = dict(cached["sources"])
    for f in map(Path, (screen.__file__, screen.RULE, screen.past.__file__, panel.__file__,
                        m.__file__, m.RULE, m.c.__file__, m.src.__file__, h.__file__)):
        assert sources.setdefault(f.name, m.o.sha(f)) == m.o.sha(f)
    sources[Path(shared.__file__).name] = m.o.sha(Path(shared.__file__))
    sources[Path(__file__).name] = m.o.sha(Path(__file__))
    result.update({k: cached[k] for k in ("windows", "runtime", "swift_version", "stress_bars")})
    result.update(sources=sources, inputs=list(dict.fromkeys([*cached["inputs"], SHA, panel.DIGEST,
                  h.verify.DIGEST, base.SHA, m.policy.weeks.SHA])), reused=cached["keys"],
                  max_dd=m.src.MAX_DD, target=m.TARGET, changes={}, verified={})
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(max_workers=2) as pool:
        folder = Path(tmp)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        exe = screen.build(folder)
        jobs = {}
        for name in h.NAMES:
            if name == h.prior.NAME:
                _, (book, market, grid, _, _) = h.prior.source.earlier()
            else:
                raw, _, broad, market, grid = start(name)
                book = m.policy.weeks.recover(raw, broad, daily["periods"][name]["added"])
            assert [grid[288], grid[-1]] == result["windows"][name]
            records = coverage["periods"][name]["records"]
            native = history["periods"][name]["broad"]
            proof = screen.screen(native, records, exe)
            info = screen.past.pack(folder, name, book, market, grid, cached["stress_bars"][name], records, proof)
            assert dict(info, pool=len(native)) == cached["selection"][name]
            print("prepared", name, info["kept"], flush=True)
            jobs[name] = pool.submit(subprocess.run, [m.src.VBT, "-m", MODULE, "--window", folder, name], check=True)
        periods = result["periods"]
        locks = {}
        for name, job in jobs.items():
            if name in h.NAMES[3:]:
                locks[name] = lock(periods, cached["windows"], name, ref["periods"])
                print("selected", name, locks[name]["key"], flush=True)
            job.result()
            outcome = json.loads(gzip.decompress((folder/f"{name}-results.gz").read_bytes()))
            periods[name] = outcome
            result["changes"][name] = {l: panel.difference(originals[name][l], outcome[l]) for l in h.CLOCKS}
        result["folds"] = h.folds(periods, result["windows"], ref["periods"])
        for n, choice in locks.items():
            assert all(result["folds"][n][k] == v for k, v in choice.items())
        result["hindsight"] = {label: h.report(periods, label) for label in h.CLOCKS}
        result["blockers"] = shared.blockers(periods, result["changes"]["recent"]["all"]["passed"])
        keys = audit_keys(old, result)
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
