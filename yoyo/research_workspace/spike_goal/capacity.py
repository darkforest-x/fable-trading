"""Evaluate target geometry, never fills, with one change to the frozen OKX5 desk.

.venv/bin/python -m yoyo.research_workspace.spike_goal.capacity <output directory>
"""
import math
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from types import FunctionType, SimpleNamespace

from ..playbook_recovery.replay import UNIVERSE
from . import capital as c
from . import observe as obs

BASE = obs.ROOT / "experiments/active/exp-spike-m1m4-okx5-capital-20261219-v1"
H = 3600000
DAY = 24 * H


def warm_starts(start):
    """Match the closed-bar warmups in the pinned desk's Prefix constructor."""
    def ceil(t, step):
        return (t + step - 1) // step * step
    return {"4H": ceil(start - 50 * DAY, 4 * H), "1H": ceil(start - 16 * DAY, H),
            "5m": (start - 5 * DAY) // (4 * H) * (4 * H)}


def peers(forward, symbols):
    first = {}
    for s in symbols:
        with forward.connect(obs.RUNTIME, s) as db:
            first[s] = {k: db.execute("SELECT MIN(t) FROM candles WHERE period=?", (k,)).fetchone()[0]
                        for k in warm_starts(0)}
            if None in first[s].values():
                raise ValueError(f"Missing period for {s}")
    return first


def available(first, start):
    bounds = warm_starts(start)
    return tuple(s for s, book in first.items() if all(book[k] <= t for k, t in bounds.items()))


def adapter(forward, paper, symbols):
    # Give each week private namespaces, without altering the running desk.
    reader = obs.capture(forward)
    reader.__globals__["SYMBOLS"] = symbols
    f = paper.plan
    plan = FunctionType(f.__code__, dict(f.__globals__, SYMBOLS=symbols), f.__name__, f.__defaults__, f.__closure__)
    return reader, SimpleNamespace(plan=plan)


def geometry(rows):
    events = list(c.first_events(rows))
    far, split, runners = [], [], []
    for r in events:
        stop, first, final = r["levels"]
        p, side = r["entry"], r["side"]
        size = min(c.RISK / (side * (p - stop)), c.CAP / p)
        assert size > 0 and (first - p) * side > 0
        if final is None:
            runners.append(r["event"])
            continue
        assert side * (final - first) >= 0
        far.append(1 + size * side * (final - p))
        split.append(1 + size * side * ((first + final) / 2 - p))
    return dict(reviews=len(rows), eligible=sum("levels" in r for r in rows), distinct=len(events),
                models=dict(Counter(r["model"] for r in events)), runners=runners,
                fixed_far=math.prod(far), fixed_split=math.prod(split),
                full_fixed_coverage=not runners)


def compare(base, enlarged, original):
    def entries(records, m4):
        def values(r):
            return {k: list(v) if isinstance(v, tuple) else v for k, v in r.items() if k != "evidence"}
        return sorted([values(r) for r in records if r["symbol"] in original
                       and r["model"].startswith("M4") == m4], key=lambda r: (r["event"], r["t"]))
    before, after = entries(base, False), entries(enlarged, False)
    if before != after:
        raise ValueError("Changing peers changed non-ranking reviews")
    old, new = entries(base, True), entries(enlarged, True)
    if [(r["event"], r["t"]) for r in old] != [(r["event"], r["t"]) for r in new]:
        raise ValueError("Changed M4 detector clock")
    return dict(unchanged_other=len(before), common_m4=len(old), changed_m4=sum(x != y for x, y in zip(old, new)),
                baseline=geometry(base), expanded=geometry(enlarged),
                shared=geometry([r for r in enlarged if r["symbol"] in original]),
                added=geometry([r for r in enlarged if r["symbol"] not in original]))


def run():
    base = c.read(BASE, "reviews")
    build, forward, paper = obs.load_adapter()
    original = tuple(base["symbols"])
    assert original == forward.SYMBOLS
    symbols = tuple(dict.fromkeys([*original, *(s + "-USDT-SWAP" for s in UNIVERSE)]))
    assert len(symbols) == len(set(UNIVERSE)) == 26
    first = peers(forward, symbols)
    for path, sha in base["sources"].items():
        if path != "swift":
            assert obs.sha(obs.SOURCE / path) == sha
    assert {k: tuple(v) for k, v in base["windows"].items()} == obs.PERIODS
    with tempfile.TemporaryDirectory() as root:
        exe = build.build(Path(root))
        assert obs.sha(exe.parent / "Source.swift") == base["sources"]["swift"]

        def job(prior):
            group, start, cut = prior["period"], prior["start"], prior["cutoff"]
            universe = available(first, start)
            assert universe[:len(original)] == original
            reader, policy = adapter(forward, paper, universe)
            batch = reader(obs.RUNTIME, exe, cut)
            assert batch["week"] == prior["week"] and batch["close_ms"] == cut
            rows = obs.decisions(batch, *obs.PERIODS[group], policy, forward)
            at = prior["prefix_check"]
            if at is not None:
                prefix = reader(obs.RUNTIME, exe, at)
                assert prefix["reviews"] == [r for r in batch["reviews"] if r["observed"] <= at]
            compare(prior["rows"], rows, original)
            return dict(period=group, week=batch["week"], start=start, cutoff=cut, prefix_check=at,
                        missing=[s for s in symbols if s not in universe], rows=rows)

        with ThreadPoolExecutor(max_workers=3) as pool:
            batches = []
            for b in pool.map(job, base["batches"]):
                batches.append(b)
                print(b["period"], b["week"], len(b["rows"]), flush=True)
    summary = {}
    for name in obs.PERIODS:
        def group(records):
            return [r for b in records if b["period"] == name for r in b["rows"]]
        summary[name] = compare(group(base["batches"]), group(batches), original)
        print(name, summary[name], flush=True)
    return dict(created=datetime.now(timezone.utc).isoformat(), baseline_sha=c.FILES["reviews"], first=first,
                sources=base["sources"], windows=obs.PERIODS, symbols=symbols, batches=batches, summary=summary)


if __name__ == "__main__":
    path = Path(sys.argv[1]) / "okx26-capacity.json.gz"
    if path.exists():
        raise FileExistsError(path)
    data = c.pack(run())
    with path.open("xb") as f:
        f.write(data)
