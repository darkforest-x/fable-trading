"""Compare one prior cost screen across the unchanged 800-key Mac panel.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_room_grid <directory>
Cached keys are never scanned again. Ranking uses only earlier contiguous
closed halves. Common admissibility and winners are post hoc diagnostics.
"""
from concurrent.futures import ThreadPoolExecutor
import gzip
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_protected_room as room

m, h = room.m, room.history
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_room_grid"
SOURCE = m.p.ROOT/"exp-spike-mac-v6-protected-room-okx26-20261220-v1"/"okx26-mac-v6-protected-room.json.gz"
SHA = "076390ffe8f42f03e6c593d83da7466a4efeb315e4a2c6d72e085d8f71ad5e03"
ORIGINAL = m.p.ROOT/"exp-spike-mac-v6-prior-grid-okx26-20261220-v1"/"okx26-mac-v6-prior-grid.json.gz"
DIGEST = "ac940d16890d1a613c6a28f3e77d031de4bff8584ed9daf1ce8c1ba44fab2dc3"


def difference(before, after):
    """Never compare a best setting against a different setting."""
    assert before.keys() == after.keys() and before
    out = {}
    for k in sorted(before):
        a, b = before[k], after[k]
        assert (a["slots"], a["scale"]) == (b["slots"], b["scale"])
        out[k] = (b["end"]-a["end"], b["max_dd"]-a["max_dd"], h.within(a), h.within(b))
    return dict(improved=sum(x > 1.e-6 for x, _, _, _ in out.values()),
                worse=sum(x < -1.e-6 for x, _, _, _ in out.values()),
                higher_dd=sum(y > 1.e-9 for _, y, _, _ in out.values()),
                lost=sum(a and not b for _, _, a, b in out.values()),
                gained=sum(b and not a for _, _, a, b in out.values()),
                profitable=sum(r["end"] > m.c.CAPITAL for r in after.values()),
                passed=sorted(k for k, r in after.items() if h.within(r) and r["end"] > m.TARGET))


def digest(orders):
    return sha256(json.dumps(orders, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def evaluate(folder, name):
    import pandas as pd
    import vectorbt as vbt

    cached = m.p.archive(SOURCE, SHA)
    assert cached["runtime"] == [sys.version.split()[0], vbt.__version__, np.__version__, pd.__version__]
    groups = json.loads(gzip.decompress((folder/f"{name}.gz").read_bytes()))
    output = {}
    with np.load(folder/f"{name}.npz", allow_pickle=False) as paths:
        for label in h.CLOCKS:
            ref = cached["periods"][name][label]
            group = groups[label]
            assert len(group["rows"]) == ref["kept"] and group["payers"] == ref["eligible"]
            stats, new = h.extend(group["rows"], paths[label], paths["grid"], ref["accounts"])
            assert len(new) == 797 and set(new).isdisjoint(ref["accounts"])
            for k, fills in new.items():
                stats[k]["fills_sha"] = digest(fills)
            output[label] = stats
            print(name, label, len(new), flush=True)
            del new
    (folder/f"{name}-results.gz").write_bytes(m.c.pack(output))


def wanted(previous, current, change, summary):
    """Audit all chronological picks, all original-clock passers, and common-risk extrema."""
    keys = {h.prior.V5}
    for folds in (previous, current):
        keys.update(r["key"] for r in folds.values() if r["key"])
    for period in change.values():
        keys.update(period["all"]["passed"])
    for part in summary.values():
        common = part["all_windows"]
        keys.update(k for k in (common["floor_key"], common["peaks"]["recent"]["key"]) if k)
    return sorted(keys)


def verify(folder, name, keys, periods):
    groups = json.loads(gzip.decompress((folder/f"{name}.gz").read_bytes()))
    with np.load(folder/f"{name}-stress.npz", allow_pickle=False) as file:
        bars = dict(file)
    records = {}
    with np.load(folder/f"{name}.npz", allow_pickle=False) as file:
        grid = file["grid"]
        configs = h.grid_keys()
        for label in h.CLOCKS:
            group, tape = groups[label], file[label]
            rows, legs = group["rows"], group["legs"]
            verified = records[label] = {}
            for key in keys:
                ref = periods[label][key]
                if "fills_sha" not in ref:
                    verified[key] = dict(cached=True, audit=ref["audit"], intrabar=ref["intrabar"])
                    continue
                if ref["insolvent"]:
                    verified[key] = dict(insolvent=True)
                    continue
                slots, scale = configs[key]
                variant, cfg = key.split("@")
                nav, nominal, fills, states = m.weights(rows, tape, len(grid), slots, scale, variant=variant)
                assert ref["fills_sha"] == digest(fills)
                check = m.metrics(rows, nav, nominal, fills, states, slots, scale)
                assert all(check[k] == ref[k] for k in check)
                audit = m.audit(rows, tape, grid, cfg, fills, folder/"risk", folder/"seat", variant)
                stress = m.intrabar(nav, fills, legs, bars)
                assert stress["wick_dd"] >= ref["max_dd"]-1.e-9
                verified[key] = dict(cached=False, audit=audit, intrabar=stress, orders=fills)
    return records


def main(root):
    target = root/"okx26-mac-v6-room-grid.json.gz"
    if target.exists():
        raise FileExistsError(target)
    cached = m.p.archive(SOURCE, SHA)
    old = m.p.archive(ORIGINAL, DIGEST)
    scan = m.p.archive(h.verify.FILE, h.verify.DIGEST)
    base = m.frozen.extra.frozen
    ref = m.p.archive(base.SOURCE, base.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    fixed = m.p.archive(m.rule.clock.SOURCE, m.rule.clock.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert cached["windows"] == old["windows"] and old["inherited"] == h.verify.DIGEST
    assert cached["runtime"] == old["runtime"] == scan["runtime"]
    assert all(result[k] == cached[k] == old[k] for k in ("risk", "versions", "costs"))
    assert result["risk"] == scan["reference_risk"] and tuple(scan["slots"]) == m.src.LIMITS
    assert scan["eighths"] == m.EIGHTHS and tuple(scan["scales"]) == m.SCALES and len(h.grid_keys()) == 800
    assert old["target"] == m.TARGET and old["max_dd"] == m.src.MAX_DD
    assert cached["swift_version"] == subprocess.check_output(["swiftc", "--version"], text=True)
    assert tuple(cached["keys"]) == room.cover.KEYS
    originals = {**old["periods"], **scan["periods"]}
    assert set(originals) == set(h.NAMES)
    for file in map(Path, (room.__file__, room.RULE, m.__file__, m.c.__file__, m.RULE, m.src.__file__)):
        assert cached["sources"][file.name] == m.o.sha(file)
    assert old["sources"][Path(h.__file__).name] == m.o.sha(Path(h.__file__))
    assert h.folds(originals, old["windows"], ref["periods"]) == old["folds"]
    assert all(h.report(originals, label) == old["hindsight"][label] for label in h.CLOCKS)
    sources = dict(cached["sources"])
    for file in map(Path, (__file__, h.__file__, h.prior.__file__)):
        sources[file.name] = m.o.sha(file)
    result.update(windows=cached["windows"], runtime=cached["runtime"], swift_version=cached["swift_version"],
                  sources=sources, inputs=[*cached["inputs"], SHA, DIGEST, h.verify.DIGEST],
                  max_dd=m.src.MAX_DD, target=m.TARGET, reused=cached["keys"], stress_bars=cached["stress_bars"],
                  changes={}, verified={})
    closed = {k: (end, fixed["periods"][k]["contributions"])
              for k, (_, end) in m.rule.source.WINDOWS.items() if k != "recent"}
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(max_workers=2) as pool:
        folder = Path(tmp)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        obs, exe = m.rule.clock.build(folder), room.build(folder)
        jobs = {}
        for name in h.NAMES:
            if name == h.prior.NAME:
                _, (book, market, grid, earlier, _) = h.prior.source.earlier()
                proof = earlier["proof"]
                assert proof == old["proof"]
            else:
                raw, _, broad, market, grid = start(name)
                book = m.policy.weeks.recover(raw, broad, daily["periods"][name]["added"])
                proof = ref["periods"][name]["proof"]
            assert [grid[288], grid[-1]] == result["windows"][name]
            info = room.prepare(folder, name, book, proof, market, grid, closed, obs, exe,
                                cached["stress_bars"][name])
            assert info == cached["selection"][name]
            print("prepared", name, info["kept"], flush=True)
            jobs[name] = pool.submit(subprocess.run, [m.src.VBT, "-m", MODULE, "--window", folder, name], check=True)
        periods = result["periods"]
        for name, job in jobs.items():
            job.result()
            outcome = json.loads(gzip.decompress((folder/f"{name}-results.gz").read_bytes()))
            periods[name] = outcome
            result["changes"][name] = {l: difference(originals[name][l], outcome[l]) for l in h.CLOCKS}
        result["folds"] = h.folds(periods, result["windows"], ref["periods"])
        result["hindsight"] = {label: h.report(periods, label) for label in h.CLOCKS}
        keys = wanted(old["folds"], result["folds"], result["changes"], result["hindsight"]["all"])
        print("audit", keys, flush=True)
        for name in h.NAMES:
            result["verified"][name] = verify(folder, name, keys, periods[name])
            print("verified", name, flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    if sys.argv[1] == "--window":
        evaluate(Path(sys.argv[2]), sys.argv[3])
    else:
        main(Path(sys.argv[1]))
