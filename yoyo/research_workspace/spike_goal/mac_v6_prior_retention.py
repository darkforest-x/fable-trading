"""Minimum original paid-ID losses in the foresight-only Mac first-half frontier.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_prior_retention <directory>
The objective is set intersection with the original funded book. A missing fill
can be displaced indirectly. No hindsight decision is available at live entry.
"""
from bisect import bisect_right
from collections import defaultdict
import gzip
import json
from math import isclose
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_prior_payers as panel

m, week, bound, search = panel.m, panel.week, panel.bound, panel.search
history, NAME = panel.history, panel.NAME
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_prior_retention"
SOURCE = m.p.ROOT/"exp-spike-mac-v6-prior-payers-okx26-20261220-v1"/"okx26-mac-v6-prior-payers.json.gz"
SHA = "77d61fa1e5c0e5462c0b8794c73a16fcf3a65c4d6e3672093ec2a824be012a73"


def frontier(rows, tape, original, scale, fraction, limit=search.LIMIT):
    """Only compare flat suffixes with the same retained count and starting index."""
    times = [t["i"] for t in rows]
    events = {t["event"] for t in rows}
    assert times == sorted(times) and len(events) == len(rows) and original <= events
    assert 0 < limit < 1 and all(t["payer"] and t["last"] > t["i"] for t in rows)
    incoming = [defaultdict(list) for _ in range(len(rows)+1)]
    incoming[0][0].append((search.CAP, 1., ()))
    evaluated = width = 0
    for i in range(len(rows)):
        current = {count: search.pareto(group) for count, group in incoming[i].items() if group}
        incoming[i].clear()
        width = max(width, sum(map(len, current.values())))
        for count, labels in current.items():
            incoming[i+1][count].extend(labels)
        for path, end in search.connected(rows, i):
            evaluated += 1
            info = search.segment(rows, tape, path, end, scale, fraction, limit)
            if isinstance(info, str):
                continue
            kept = sum(rows[j]["event"] in original for j in path)
            dest = bisect_right(times, end)
            factor = info["end"]
            for count, labels in current.items():
                group = incoming[dest][count+kept]
                for equity, ratio, prefix in labels:
                    if ratio*info["low"] > 1-limit:
                        updated = min(ratio*factor, factor/info["high"])
                        group.append((equity*factor, updated, prefix+path))
    best = {count: search.pareto(values)[0] for count, values in incoming[-1].items() if values}
    assert 0 in best and max(best) <= len(original)
    return best, dict(evaluated=evaluated, width=width)


def boundary(best, total, target=m.TARGET):
    """Check every larger count, including any holes in the feasible set."""
    assert best and min(best) >= 0 and max(best) <= total
    hits = [k for k, v in best.items() if v[0] > target]
    if not hits:
        raise ValueError("No target witness")
    keep = max(hits)
    larger = [k for k in best if k > keep]
    next_best = max(larger, key=lambda k: best[k][0], default=None)
    assert next_best is None or best[next_best][0] <= target
    return dict(retained=keep, absent=total-keep, original=total, higher=next_best,
                ends=[best[k][0] if k in best else None for k in range(total+1)])


def analyze(folder, key, quotes, rows, tape, grid, legs, bars, baseline, ceiling):
    base_nav, _, base = week.account(quotes, tape, grid, key, legs, bars)
    week.cover.check_original(base, baseline, baseline.get("orders"))
    original = {o["event"] for o in base["orders"]}
    assert len(original) == base["trades"]
    fraction, cfg = key.split("@")
    best, proof = frontier(rows, tape, original, baseline["scale"], fraction)
    assert proof["evaluated"] == ceiling["evaluated"]
    assert isclose(max(v[0] for v in best.values()), ceiling["bounded"]["end"], rel_tol=1.e-9)
    proof.update(boundary(best, len(original)))
    checks = []
    for name, count in (("witness", proof["retained"]), ("more", proof["higher"])):
        if count is None:
            continue
        chosen = [rows[i] for i in best[count][2]]
        nav, orders, stats = week.account(chosen, tape, grid, key, legs, bars)
        bound.certify(nav, stats, best[count], rows)
        assert week.qualified(stats) == (name == "witness")
        ids = {o["event"] for o in orders}
        assert len(ids & original) == count and len(ids) == stats["trades"]
        stats.update(removed=sorted(original-ids), replacements=sorted(ids-original),
                     stress_passed=week.qualified(stats, stress=True),
                     audit=m.audit(chosen, tape, grid, cfg, orders, folder/"risk", folder/"seat", fraction))
        proof[name] = stats
        checks.append((stats, nav))
    proof.update(base_end=base["end"], base_dd=base["max_dd"], full_ceiling=ceiling["bounded"]["end"])
    return proof, [(base, base_nav), *checks]


def evaluate(folder):
    import pandas as pd
    import vectorbt as vbt

    upper = m.p.archive(SOURCE, SHA)
    scan = m.p.archive(panel.SOURCE, panel.SHA)
    assert upper["runtime"] == [sys.version.split()[0], vbt.__version__, np.__version__, pd.__version__]
    data = json.loads(gzip.decompress((folder/"books.gz").read_bytes()))
    with np.load(folder/f"{NAME}-stress.npz", allow_pickle=False) as f:
        bars = dict(f)
    output = {}
    keys = upper["periods"][NAME]["all"]["summary"]["passed"]
    assert len(keys) == len(set(keys)) == 34
    with np.load(folder/"paths.npz", allow_pickle=False) as f:
        for label in history.CLOCKS:
            old = upper["periods"][NAME][label]
            assert set(keys) <= set(old["summary"]["passed"])
            base = scan["periods"][NAME][label]
            quotes, eligible = bound.restore(data[label]["rows"], base[upper["locked"]])
            grid, tape = f["grid"], f[label]
            results = output[label] = {}
            for start in range(0, len(keys), 8):
                checks = []
                for key in keys[start:start+8]:
                    results[key], runs = analyze(folder, key, quotes, eligible, tape, grid, data[label]["legs"],
                                                 bars, base[key], old["accounts"][key])
                    checks.extend(runs)
                panel.check(pd.DataFrame({i: v for i, (_, v) in enumerate(checks)}),
                            [a for a, _ in checks], "end", "max_dd")
            print(label, len(results), min(r["absent"] for r in results.values()), flush=True)
    (folder/"out.gz").write_bytes(m.c.pack({NAME: output}))


def main(root):
    target = root/"okx26-mac-v6-prior-retention.json.gz"
    if target.exists():
        raise FileExistsError(target)
    upper = m.p.archive(SOURCE, SHA)
    prior = m.p.archive(history.SOURCE, history.SHA)
    assert upper["hindsight_only"] and panel.SHA in upper["inputs"] and history.SHA in upper["inputs"]
    assert all(upper[k] == prior[k] for k in
               ("versions", "costs", "risk", "max_dd", "target", "runtime", "swift_version", "stress_bars", "counts"))
    assert upper["max_dd"] == search.LIMIT and upper["target"] == m.TARGET
    assert upper["swift_version"] == subprocess.check_output(["swiftc", "--version"], text=True)
    result = {k: v for k, v in upper.items() if k not in ("periods", "keys")}
    sources = result["sources"]
    for path in map(Path, (panel.__file__, bound.__file__, search.__file__, search.prior.__file__, m.__file__,
                           m.RULE, history.__file__, week.__file__, m.c.__file__, m.src.__file__)):
        assert sources[path.name] == m.o.sha(path)
    sources[Path(__file__).name] = m.o.sha(Path(__file__))
    result["inputs"] = [*result["inputs"], SHA]
    result["keys"] = upper["periods"][NAME]["all"]["summary"]["passed"]
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        bound.prepare(folder, prior)
        subprocess.run([m.src.VBT, "-m", MODULE, "--vectorbt", folder], check=True)
        result["periods"] = json.loads(gzip.decompress((folder/"out.gz").read_bytes()))
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    if sys.argv[1] == "--vectorbt":
        evaluate(Path(sys.argv[2]))
    else:
        main(Path(sys.argv[1]))
