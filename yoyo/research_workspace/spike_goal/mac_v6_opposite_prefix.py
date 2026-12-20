"""Replay native publication prefixes for every recorded Mac opposite-plan veto.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_v6_opposite_prefix <directory>
The targets are archived positives, not a reconstruction of the entire universe.
Neither the trade result nor the live position's future release selects a source.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
import tempfile
import traceback

from . import mac_v6_cross_quote as quote
from . import mac_v6_open_gap as gap
from . import mac_v6_opposite_grid as grid

boundary = quote.boundary
q = boundary.check
m, ref, p, o = q.m, q.ref, q.p, q.o


def snapshot(decisions, evidence):
    """Freeze all named references, including multiple vetoes on the same source."""
    references = {}
    for key, row in decisions.items():
        keys = row["opposite"]
        assert row["keep"] == (not keys) and keys == sorted(set(keys))
        assert set(row["simultaneous"]) <= set(keys)
        for k in keys:
            event = evidence[k]
            assert event["symbol"] == row["symbol"] and event["side"] == -row["side"]
            arrival = event["signal"]+o.FIVE
            assert arrival <= row["time"] and (arrival == row["time"]) == (k in row["simultaneous"])
            references.setdefault(k, []).append(key)
    return {k: sorted(references[k]) for k in sorted(references)}


def route(job, data):
    name, key, event = job
    if not key.startswith("H4Struct/"):
        return q.route(job, data)
    branch, stamp, clock = ref.route(key, {})
    assert branch == ref.H4 and clock == "rows"
    matches = [(b, r) for b in data[branch]["batches"] if b["period"] == name
               and b["start"] < event["signal"] < b["expires"]
               for r in b[clock] if r["t"] == event["signal"] and r["event"] == stamp]
    (batch, row), = matches
    assert row["symbol"] == event["symbol"] and row["side"] == event["side"]
    assert row["symbol"] not in batch["missing"] and row["arm"] in ("V4.2", "V4.2-both")
    return branch, clock, batch, row


def covered(references, verified, failures):
    assert not verified.keys() & failures.keys()
    assert verified.keys() | failures.keys() == references.keys()
    all_ids = {key for group in references.values() for key in group}
    unknown = {key for k in failures for key in references[k]}
    any_ok = {key for k in verified for key in references[k]}
    return dict(total=len(all_ids), links=sum(map(len, references.values())),
                complete=sorted(all_ids-unknown), partial=sorted(unknown & any_ok),
                unsupported=sorted(all_ids-any_ok))


def main(root):
    target = root/"okx26-mac-v6-opposite-prefix.json.gz"
    if target.exists():
        raise FileExistsError(target)
    inputs = []

    def read(path, digest):
        if digest not in inputs:
            inputs.append(digest)
        return p.archive(path, digest)

    old = read(grid.SOURCE, grid.SHA)
    first = read(q.paid.SOURCE, q.paid.SHA)
    previous = read(boundary.SOURCE, boundary.SHA)
    patch = read(quote.SOURCE, quote.SHA)
    assert previous["windows"] == first["windows"] == old["windows"] == patch["windows"]
    periods, jobs = {}, []
    for n, bucket in old["selection"].items():
        evidence = first["invitations"][n]["evidence"]
        mapping = snapshot(bucket["proof"], evidence)
        periods[n] = dict(references=mapping, proof={}, failures={})
        for k in mapping:
            assert not evidence[k]["supplement"] and k not in previous["periods"][n]["proof"]
            jobs.append((n, k, evidence[k]))
    assert len(jobs) == 341 and len(set(k for _, k, _ in jobs)) == 285
    build, fw, paper = o.load_adapter()
    assert previous["engines"] == ref.radar.ENGINES and previous["desk"] == o.DESK
    assert previous["minimum_stop"] == paper.MIN_STOP_FRACTION
    swift = subprocess.check_output(["swiftc", "--version"], text=True)
    assert old["swift_version"] == previous["swift_version"] == patch["swift_version"] == swift
    assert o.sha(ref.half.mac.TAB) == ref.half.mac.TAB_SHA
    # The boundary audit added the injectable observer to the shared verifier.
    expected = {**previous["sources"], **patch["sources"]}
    files = [q.__file__, ref.__file__, ref.ref.__file__, ref.radar.__file__, ref.h.__file__,
             ref.h.four.__file__, ref.h.local.__file__, ref.half.mac.__file__, ref.half.mac.half.__file__,
             ref.hour.__file__, ref.two.ret.__file__, ref.two.ret.two.__file__, ref.chart.__file__,
             ref.ref.five.__file__, fw.__file__, ref.half.mac.TAB, ref.radar.BRIDGE, q.five.__file__,
             q.five.five.__file__, q.five.five.BRIDGE, q.context.__file__, q.boxes.__file__,
             ref.ref.week.first.__file__, q.cross.__file__, q.cross.RULE]
    sources = {f.name: o.sha(f) for f in map(Path, files)}
    assert all(expected[k] == v for k, v in sources.items())
    sources[Path(__file__).name] = o.sha(Path(__file__))
    origins = q.feeds(read, paper.MIN_STOP_FRACTION)
    tasks = [route(job, origins) for job in jobs]
    branches = sorted(set(task[0] for task in tasks))
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(max_workers=2) as pool:
        folder = Path(tmp)

        def compile_one(k):
            if k != q.FIVE:
                return ref.compile_branch(build, folder, k, origins[k])
            meta = origins[k]["native"]
            assert meta["engines"] == ref.radar.ENGINES and meta["desk"] == o.DESK
            return ref.h.native(build, folder/k, q.five.five.source(), meta, False)

        exes = dict(zip(branches, pool.map(compile_one, branches)))
        print("compiled", branches, flush=True)

        def run(i):
            task = tasks[i]
            try:
                observation = q.verify(fw, exes[task[0]], task, jobs[i][2], paper.MIN_STOP_FRACTION)
                return observation, None
            except (AssertionError, ValueError, KeyError, subprocess.CalledProcessError) as err:
                last = traceback.extract_tb(err.__traceback__)[-1]
                return None, dict(branch=task[0], clock=task[1], error=type(err).__name__, detail=str(err),
                                  line=last.lineno, file=Path(last.filename).name)

        for i, ((n, k, _), (proof, failure)) in enumerate(zip(jobs, pool.map(run, range(len(tasks)))), 1):
            if failure:
                periods[n]["failures"][k] = failure
            else:
                periods[n]["proof"][k] = proof
            if i % 50 == 0 or i == len(jobs):
                print(i, "observed", sum(len(r["failures"]) for r in periods.values()), "exceptions", flush=True)
    identity = read(q.IDENTITY, q.DIGEST)
    recent = read(gap.PREFIX, gap.DIGEST)
    assert identity["windows"] == old["windows"] and recent["window"] == old["windows"]["recent"]
    for n, info in periods.items():
        info["previous"] = []
        for key, item in list(info["proof"].items()):
            try:
                q.compare(item, identity["periods"][n]["broad"][key])
                if n == "recent" and key in recent["proof"]:
                    older = recent["proof"][key]
                    assert all(item[f] == v for f, v in older.items())
                    info["previous"].append(key)
            except (AssertionError, KeyError) as err:
                info["failures"][key] = dict(error="Receipt mismatch", detail=str(err), observation=item)
                del info["proof"][key]
        info["coverage"] = covered(info["references"], info["proof"], info["failures"])
        info["counts"] = dict(Counter(item["branch"] for item in info["proof"].values()))
    result = dict(periods=periods, sources=sources, inputs=inputs, windows=old["windows"],
                  swift_version=swift, engines=ref.radar.ENGINES, desk=o.DESK,
                  minimum_stop=paper.MIN_STOP_FRACTION, python=sys.version.split()[0])
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
