"""Extend the original Mac fractions grid to one earlier historical half.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_prior_grid <directory>
No new settings or fill policy. The earlier fold reuses the three-half selector.
Cross-window extrema are measured only after locking all historical folds.
"""
import gzip
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_prior_half as prior

m, verify = prior.m, prior.verify
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_prior_grid"
SOURCE = m.p.ROOT/"exp-spike-mac-v6-prior-half-okx26-20261220-v1"/"okx26-mac-v6-prior-half.json.gz"
SHA = "662bc20929b67ebc65688dcbf130f3ef92a5d1d667d2eca9120758b3cc0e0818"
NAMES = (prior.NAME, *m.EARLIER, *m.LATER)
CLOCKS = ("all", "matched", "random1", "random2")


def grid_keys():
    return {f"{fraction}@{m.identifier(limit, scale)}": (limit, scale)
            for fraction in m.EIGHTHS for limit in m.src.LIMITS for scale in m.SCALES}


def select(earlier, windows, test, first_signal):
    """Only accept three adjacent completed halves, ending before any decision."""
    names = sorted(earlier, key=lambda n: windows[n][0])
    assert len(names) == len(m.EARLIER) and test not in names and "recent" not in names
    assert all(windows[n][0] < windows[n][1] for n in names)
    assert all(windows[a][1] == windows[b][0] for a, b in zip(names, names[1:]))
    cutoff = windows[names[-1]][1]
    assert cutoff <= windows[test][0] <= first_signal < windows[test][1] and cutoff < first_signal
    # Preserve the existing picker's exact scoring and tie break over three slots.
    aliases = {slot: {"all": earlier[name]["all"]} for slot, name in zip(m.EARLIER, names)}
    return dict(history=names, cutoff=cutoff, first_signal=first_signal, key=m.pick(aliases))


def within(row):
    return not row["insolvent"] and row["end"] > 0 and row["max_dd"] < m.src.MAX_DD


def bounds(groups, keys):
    """Descriptive ceilings only. Intersect on the exact same account key."""
    assert groups and keys
    safe = sorted(k for k in keys if all(within(g[k]) for g in groups.values()))
    floors = {k: min(g[k]["end"] for g in groups.values()) for k in safe}
    floor_key = max(floors, key=floors.get, default=None)
    peaks = {}
    for n, g in groups.items():
        best = max(safe, key=lambda k: g[k]["end"], default=None)
        peaks[n] = dict(key=best, end=g[best]["end"] if best else None,
                        over_target=sum(g[k]["end"] > m.TARGET for k in safe))
    return dict(total=len(keys), safe=len(safe), safe_keys=safe, peaks=peaks,
                profitable_all=sum(v > m.c.CAPITAL for v in floors.values()),
                passed_all=sum(v > m.TARGET for v in floors.values()),
                floor_key=floor_key, best_floor=floors.get(floor_key))


def report(periods, clock):
    groups = {n: periods[n][clock] for n in NAMES}
    by_key = grid_keys()
    for g in groups.values():
        assert g.keys() == by_key.keys()
        assert all((g[k]["slots"], g[k]["scale"]) == config for k, config in by_key.items())
    summary = {}
    for cap in (None, *m.src.LIMITS):
        name = "pooled" if cap is None else str(cap or "unlimited")
        keys = {k for k, (slots, _) in by_key.items() if cap is None or slots == cap}
        single = {}
        for n, g in groups.items():
            view = bounds({n: g}, keys)
            single[n] = dict(safe=view["safe"], insolvent=sum(g[k]["insolvent"] for k in keys),
                             profitable=view["profitable_all"], **view["peaks"][n])
        summary[name] = dict(single=single, all_windows=bounds(groups, keys),
                             disjoint=bounds({n: groups[n] for n in NAMES[:-1]}, keys),
                             original=bounds({n: groups[n] for n in NAMES[1:]}, keys))
    return summary


def extend(rows, tape, grid, cached):
    """Run only missing columns. Keep native valuations and account rules unchanged."""
    import pandas as pd
    import vectorbt as vbt

    stats, orders = dict(cached), {}
    for fraction in m.EIGHTHS:
        for slots in m.src.LIMITS:
            def key(scale):
                return fraction+"@"+m.identifier(slots, scale)

            def apply(clock, multiple):
                scale = int(multiple)
                k = key(scale)
                assert k not in stats
                nav, nominal, fills, status = m.weights(rows, tape, len(clock), slots, scale, variant=fraction)
                stats[k] = m.metrics(rows, nav, nominal, fills, status, slots, scale)
                orders[k] = fills
                return nav[:, None]

            columns = [s for s in m.SCALES if key(s) not in cached]
            assert len(columns) > 1
            indicator = vbt.IndicatorFactory(input_names=["clock"], param_names=["scale"],
                                              output_names=["balance"]).from_apply_func(apply)
            frame = indicator.run(pd.Series(grid), columns).balance
            valid = [s for s in columns if not stats[key(s)]["insolvent"]]
            assert list(frame.columns) == columns and list(frame.columns[(frame > 0).all(axis=0)]) == valid
            if valid:
                ret = frame[valid].vbt.to_returns().vbt.returns(freq="5min")
                np.testing.assert_allclose(ret.total()+1, [stats[key(s)]["end"]/m.c.CAPITAL for s in valid],
                                           rtol=1.e-9, atol=1.e-9)
                np.testing.assert_allclose(-ret.max_drawdown(), [stats[key(s)]["max_dd"] for s in valid],
                                           rtol=0, atol=1.e-8)
    assert orders.keys() == grid_keys().keys()-cached.keys()
    return stats, orders


def evaluate(folder):
    import pandas as pd
    import vectorbt as vbt

    old = m.p.archive(SOURCE, SHA)
    assert [sys.version.split()[0], vbt.__version__, np.__version__, pd.__version__] == old["runtime"]
    inputs = json.loads(gzip.decompress((folder/"books.gz").read_bytes()))
    assert set(inputs) == set(CLOCKS) and not any(old["changed"].values())
    output = {}
    with np.load(folder/"paths.npz", allow_pickle=False) as data:
        for label, items in inputs.items():
            rows, tape, grid = items["rows"], data[label], data["grid"]
            stats, fills = extend(rows, tape, grid, old["accounts"][label])
            for slots in m.src.LIMITS:
                key = m.best({k: r for k, r in stats.items() if r["slots"] == slots})
                if key is not None and key in fills:
                    variant, cfg = key.split("@")
                    stats[key]["audit"] = m.audit(rows, tape, grid, cfg, fills[key], folder/"risk",
                                                  folder/"seat", variant)
            output[label] = stats
            print(label, len(stats), len(fills), flush=True)
    (folder/"out.gz").write_bytes(m.c.pack(output))


def folds(periods, windows, proof):
    locks = {}
    for n in NAMES[3:]:
        names = NAMES[:3] if n == "preceding" else m.EARLIER
        first = min(t["signal"] for t in proof[n]["proof"].values())
        locks[n] = select({k: periods[k] for k in names}, windows, n, first)
    for n, fold in locks.items():
        key = fold["key"]
        fold["outcomes"] = {c: periods[n][c][key] for c in CLOCKS} if key else {}
        fold["baseline"] = {c: periods[n][c][prior.V5] for c in CLOCKS}
    return locks


def main(root):
    target = root/"okx26-mac-v6-prior-grid.json.gz"
    if target.exists():
        raise FileExistsError(target)
    old = m.p.archive(SOURCE, SHA)
    scan = m.p.archive(verify.FILE, verify.DIGEST)
    signals = m.frozen.extra.frozen
    proof = m.p.archive(signals.SOURCE, signals.SHA)
    result, _ = m.policy.weeks.watch.prior.baseline()
    assert all(result[k] == old[k] for k in ("costs", "versions", "risk"))
    assert scan["reference_risk"] == result["risk"] and scan["runtime"] == old["runtime"]
    assert scan["costs"] == old["costs"] and scan["versions"] == old["versions"]
    assert scan["max_dd"] == m.src.MAX_DD and scan["target"] == m.TARGET
    assert tuple(scan["slots"]) == m.src.LIMITS and tuple(scan["scales"]) == m.SCALES
    assert scan["eighths"] == m.EIGHTHS and len(grid_keys()) == 800
    assert all(set(g) == {old["reference"], old["locked"], *old["hindsight"]} for g in old["accounts"].values())
    files = [Path(src) for src in (prior.__file__, m.__file__, m.src.__file__, m.c.__file__, m.RULE)]
    assert all(old["sources"][src.name] == m.o.sha(src) for src in files)
    assert old["swift_version"] == subprocess.check_output(["swiftc", "--version"], text=True)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        prior.prepare(folder, result)
        for k in ("proof", "clocks", "windows", "unmatched", "eligible", "instruments", "stress_bars",
                  "unpaired_eligible", "originals", "changed", "counts"):
            assert json.loads(gzip.decompress(m.c.pack(result[k]))) == old[k], k
        subprocess.run([m.src.VBT, "-m", MODULE, "--vectorbt", folder], check=True)
        added = json.loads(gzip.decompress((folder/"out.gz").read_bytes()))
    periods = {prior.NAME: added, **scan["periods"]}
    windows = {**old["windows"], **scan["windows"]}
    locked = folds(periods, windows, proof["periods"])
    assert all(locked[n]["key"] == scan["locked"] for n in m.LATER)
    sources = dict(old["sources"])
    sources[Path(__file__).name] = m.o.sha(Path(__file__))
    result.update(inputs=list(dict.fromkeys([*old["inputs"], SHA, verify.DIGEST, signals.SHA])),
                  periods={prior.NAME: added}, inherited=verify.DIGEST, windows=windows, sources=sources,
                  runtime=old["runtime"], swift_version=old["swift_version"], folds=locked, reused=sorted(old["accounts"]["all"]),
                  max_dd=m.src.MAX_DD, target=m.TARGET, hindsight={c: report(periods, c) for c in CLOCKS})
    for n, fold in locked.items():
        print(n, fold["key"], {k: round(v["end"], 2) for k, v in fold["outcomes"].items()}, flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    if sys.argv[1] == "--vectorbt":
        evaluate(Path(sys.argv[2]))
    else:
        main(Path(sys.argv[1]))
