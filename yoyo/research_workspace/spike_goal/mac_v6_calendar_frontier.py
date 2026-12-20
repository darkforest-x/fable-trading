"""Test original Mac calendar supply independent of the prior funding sign.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_calendar_frontier <directory>
Run the chronological account first. Only then compute an unattainable-in-real-
time ceiling with the same signed Nautilus receipts and locked two-seat risk.
"""
import argparse
import json
from math import fsum, isclose
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_maker_touch as book
from . import mac_v6_open_frontier as search

m, week, prior = search.m, search.week, search.prior
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_calendar_frontier"
SOURCE = m.p.ROOT/"exp-spike-mac-v6-open-frontier-okx26-20261220-v1"/"okx26-mac-v6-open-frontier.json.gz"
SHA = "1cff0f56af6e2d1134997e37a357d79b6033729d21e857def6dadbaa121244d6"


def prepare(folder, name, inputs, added, archive):
    """Export all and only retained contracts. The previous price experiment's keep bit is irrelevant."""
    raw, _, broad, market, grid = inputs
    full = m.policy.weeks.recover(raw, broad, added)
    alt = {m.chain.cap.key(t): t for t in full["alternative"]}
    groups, arrays, legs = {}, dict(grid=np.asarray(grid, dtype=np.int64)), {}
    for label, tickets in m.chain.cc.groups(full["tickets"]):
        history = archive[label]["proof"]
        subset = [t for t in tickets if t["event"] in history]
        assert len(subset) == len(history)
        adverse = m.chain.cap.downside(subset, alt)
        assert len(subset) == len(adverse) and all(a is b for a, b in zip(subset, adverse))
        rows, tape = m.src.pack_rows(subset, set(history), market, grid)
        for t in subset:
            h = history[t["event"]]
            assert (h["symbol"], h["side"], h["time"], h["quote"]) == (
                t["symbol"], t["side"], t["time"], t["price"])
            if label == "all":
                legs[t["event"]] = dict(i=t["i"], symbol=t["symbol"], side=t["side"],
                                        release=[leg["j"] for leg in t["legs"]])
        for r in rows:
            r["prior_payer"] = history[r["event"]]["payer"]
        groups[label], arrays[label] = rows, tape
    (folder/f"{name}.json").write_bytes(json.dumps(groups, allow_nan=False, default=lambda x: x.item()).encode())
    (folder/f"{name}-meta.gz").write_bytes(m.c.pack(legs))
    np.savez(folder/f"{name}.npz", **arrays)


def restricted(rows, original):
    """Restore both the original virtual reservations and the restricted oracle's exact order list."""
    assert all(t["payer"] for t in rows)
    baseline = [dict(t, payer=t["prior_payer"]) for t in rows]
    requested = [r["event"] for r in original["orders"]]
    ids = set(requested)
    selected = [r for r in baseline if r["event"] in ids]
    assert [t["event"] for t in selected] == requested and all(t["payer"] for t in selected)
    return baseline, selected


def compare(folder, key, rows, tape, grid, legs, bars, reference, old):
    assert key == "4/8@2x7" and rows == sorted(rows, key=m.frozen.exact.limit.order)
    fraction, cfg = key.split("@")
    base_rows, restricted_path = restricted(rows, old["bounded"])
    payers = {t["event"] for t in base_rows if t["payer"]}
    assert len(payers) == old["payers"]

    def account(items, check=None):
        nav, orders, stats = week.account(items, tape, grid, key, legs, bars)
        assert not stats["insolvent"]
        if check is not None:
            week.check_full(stats, check, check["orders"])
        else:
            stats["audit"] = m.audit(items, tape, grid, cfg, orders, folder/"risk", folder/"seat", fraction)
        stats["passed"] = week.qualified(stats)
        if bars is not None:
            stats["stress_passed"] = week.qualified(stats, stress=True)
        new = [t for t in stats["orders"] if t["event"] not in payers]
        stats.update(other_count=len(new), other_wins=sum(t["net"] > 0 for t in new),
                     other_net=fsum(t["net"] for t in new))
        return stats, nav

    base, base_nav = account(base_rows, reference)
    default, actual_nav = account(rows)
    default["movement"] = week.prior.movement(base, default)
    former, old_nav = account(restricted_path, old["bounded"])
    assert base["other_count"] == former["other_count"] == 0
    assert isclose(old["base_end"], base["end"], rel_tol=1e-9)
    (wealth, ratio, path), proof = search.optimize(rows, tape, 7, fraction)
    selected = [rows[j] for j in path]
    best, best_nav = account(selected)
    assert best["trades"] == len(selected) and best["max_dd"] < search.LIMIT
    assert isclose(wealth, best["end"], rel_tol=1e-9)
    assert isclose(ratio, best["end"]/best_nav.max(), rel_tol=1e-9)
    for other in (base, default, former):
        if other["max_dd"] < search.LIMIT:
            assert other["end"] <= best["end"]+1e-6
    proof.update(payers=len(payers), retained=len(rows), base=base, chronological=default,
                 restricted_end=former["end"], bounded=best)
    return proof, [(base, base_nav), (default, actual_nav), (former, old_nav), (best, best_nav)]


def evaluate(folder):
    import pandas as pd
    import vectorbt as vbt
    old = m.p.archive(SOURCE, SHA)
    accounts = m.p.archive(book.SOURCE, book.SHA)
    scan = m.p.archive(prior.verify.FILE, prior.verify.DIGEST)
    runtime = [sys.version.split()[0], vbt.__version__, np.__version__, pd.__version__]
    assert old["runtime"] == scan["runtime"] == runtime
    locked = m.pick({n: scan["periods"][n] for n in m.EARLIER})
    assert locked == accounts["locked"] == scan["locked"] == old["locked"]
    result = dict(runtime=runtime, periods={}, locked=locked, hindsight=[], hindsight_only=["bounded"])

    def solve(name, label, key, rows, tape, grid, legs, bars):
        reference = accounts["periods"][name][label]["accounts"][key]["base"]
        before = old["periods"][name][label]["accounts"][key]
        return compare(folder, key, rows, tape, grid, legs, bars, reference, before)

    prior.matrix(folder, result, solve)


def main(root):
    target = root/"okx26-mac-v6-calendar-frontier.json.gz"
    if target.exists():
        raise FileExistsError(target)
    old = m.p.archive(SOURCE, SHA)
    archive = m.p.archive(book.SOURCE, book.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(result[k] == old[k] == archive[k] for k in ("versions", "costs", "risk"))
    assert old["windows"] == archive["windows"] and old["stress_bars"] == archive["stress_bars"]
    assert old["target"] == m.TARGET and old["max_dd"] == search.LIMIT
    sources = dict(old["sources"])
    for path in map(Path, [m.c.__file__, m.src.__file__, m.__file__, m.RULE, week.__file__, prior.__file__]):
        assert m.o.sha(path) == sources[path.name]
    for path in map(Path, [__file__, search.__file__, book.__file__]):
        sources[path.name] = m.o.sha(path)
    result.update(inputs=list(dict.fromkeys([*old["inputs"], SHA, book.SHA, m.policy.weeks.SHA])),
                  windows=old["windows"], sources=sources, stress_bars=old["stress_bars"],
                  target=m.TARGET, max_dd=search.LIMIT,
                  swift_version=subprocess.check_output(["swiftc", "--version"], text=True))
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        for name in m.EARLIER+m.LATER:
            inputs = start(name)
            assert m.ranges(inputs, folder, name) == old["stress_bars"][name]
            prepare(folder, name, inputs, daily["periods"][name]["added"], archive["periods"][name])
            print("verified", name, flush=True)
        subprocess.run([m.src.VBT, "-m", MODULE, "--vectorbt", folder], check=True)
        import gzip
        result.update(json.loads(gzip.decompress((folder/"out.gz").read_bytes())))
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--vectorbt", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    (evaluate if args.vectorbt else main)(args.folder)
