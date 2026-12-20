"""Stress a rise in marked high water before the first target is released.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_target_distance <directory>
Use only original contract terms and completed admission snapshots. Label
the last strictly earlier batch after evaluating the full observation set.
"""
from math import fsum, isclose
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import mac_v6_stop_distance as prior

m, history = prior.m, prior.history
RULE = m.RULE.with_name("MacTargetDistance.swift")
SOURCE = m.p.ROOT/"exp-spike-mac-v6-stop-distance-okx26-20261220-v1"/"okx26-mac-v6-stop-distance.json.gz"
SHA = "5aee12dc75cfb338c6c8e13dcdcd3c1bcd872128ac343fdf66a8583123a31609"


def build(folder):
    main = folder/"main.swift"
    main.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let rows = try JSONDecoder().decode([MacTargetDistance.Snapshot].self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(rows.map(MacTargetDistance.warnings)))
""")
    exe = folder/"targets"
    subprocess.run(["swiftc", "-O", RULE, main, "-o", exe], check=True)
    return exe


def project(equity, peak, positions):
    """Mark intact positions to the limit from inside, holding runners at current marks."""
    assert 0 < equity <= peak and 1 <= len(positions) <= 2
    gains, costs = [], []
    for p in positions:
        s, u = p["side"], p["units"]
        assert s in (-1, 1) and u > 0 and p["halves"] in (1, 2)
        assert min(p["mark"], p["first"], p["stop"]) > 0 and s*(p["first"]-p["stop"]) > 0
        gains.append(u*max(0., s*(p["first"]-p["mark"])) if p["halves"] == 2 else 0.)
        costs.append(prior.distance(s, p["mark"], p["stop"], u))
    left = equity-fsum(costs)
    candidate = max(peak, equity+fsum(gains))
    current = 1.-left/peak
    pressure = 1.-left/candidate
    original, alert = current >= prior.LIMIT, pressure >= prior.LIMIT
    assert not original or alert
    return dict(growth=fsum(gains), peak=candidate, remaining=left, current=current,
                pressure=pressure, original=original, alert=alert, extra=alert and not original)


def snapshots(points, lookup, exe):
    """Lookup is restricted to quote-time fields. The observer receives no exit or outcome data."""
    observations, messages = {}, []
    for i, row in sorted(points.items(), key=lambda pair: int(pair[0])):
        if not row["entries"]:
            continue
        positions = {}
        for k, info in row["active"].items():
            t = lookup[k]
            assert t["i"] <= int(i) and (t["side"], t["stop"]) == (info["side"], info["stop"])
            assert (k in row["entries"]) == (t["i"] == int(i))
            assert t["side"]*(t["first"]-t["price"]) > 0
            if k in row["entries"]:
                assert info["halves"] == 2 and info["mark"] == t["price"]
            fields = {f: info[f] for f in ("side", "units", "halves", "mark", "stop")}
            positions[k] = dict(fields, first=t["first"])
        assert set(row["entries"]) <= positions.keys()
        message = dict(equity=row["equity"], peak=row["peak"], positions=list(positions.values()))
        estimate = project(**message)
        assert isclose(estimate["current"], row["pressure"], abs_tol=1.e-10)
        assert isclose(estimate["remaining"], row["equity"]-row["distance"], abs_tol=1.e-7)
        observations[i] = dict(estimate, time=row["time"], entries=row["entries"], positions=positions)
        messages.append(dict(message, limit=prior.LIMIT, exitCost=prior.EXIT))
    flags = [[v["original"], v["alert"]] for v in observations.values()]
    for n in (len(flags)//2, len(flags)):
        packet = json.dumps(messages[:n], allow_nan=False).encode()
        assert json.loads(subprocess.check_output([exe], input=packet)) == flags[:n]
    return observations


def score(rows, trace):
    """Next admission is inclusive at the right edge. Exclude post-breach opportunities."""
    failure = trace["breach"]
    before = [int(i) for i in rows if failure is None or int(i) < failure]
    assert len(before) == trace["entries_before"] and max(before) == trace["last"]
    positive = max(before) if failure is not None else None
    output = {}
    for variant in ("original", "alert", "extra"):
        warnings = [i for i in before if rows[str(i)][variant]]
        hits = int(positive in warnings)
        output[variant] = dict(total=len(warnings), first=warnings[0] if warnings else None, hits=hits,
                               false=len(warnings)-hits, misses=int(positive is not None)-hits)
    assert output["original"]["total"] == trace["warned_entries"]
    assert output["alert"]["total"] == output["original"]["total"]+output["extra"]["total"]
    assert output["alert"]["hits"] == output["original"]["hits"]+output["extra"]["hits"]
    return dict(output, opportunities=len(before), event=positive, breach=failure, simultaneous=trace["simultaneous"])


def main(root):
    target = root/"okx26-mac-v6-target-distance.json.gz"
    if target.exists():
        raise FileExistsError(target)
    old = m.p.archive(SOURCE, SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(result[k] == old[k] == daily[k] for k in ("risk", "costs", "versions"))
    assert old["max_dd"] == prior.LIMIT and old["sources"][Path(prior.__file__).name] == m.o.sha(Path(prior.__file__))
    result.update({k: old[k] for k in ("windows", "keys", "locked", "hindsight", "max_dd", "target")})
    result.update(inputs=[*old["inputs"], SHA], sources={**old["sources"], RULE.name: m.o.sha(RULE),
                  Path(__file__).name: m.o.sha(Path(__file__))},
                  swift_version=subprocess.check_output(["swiftc", "--version"], text=True))
    with tempfile.TemporaryDirectory() as tmp:
        exe = build(Path(tmp))
        for name in history.NAMES:
            if name == history.prior.NAME:
                _, (book, _, grid, _, _) = history.prior.source.earlier()
            else:
                raw, _, broad, _, grid = start(name)
                book = m.policy.weeks.recover(raw, broad, daily["periods"][name]["added"])
            assert [grid[288], grid[-1]] == result["windows"][name]
            output = result["periods"][name] = {}
            groups = dict(m.chain.cc.groups(book["tickets"]))
            history.prior.early.paired(groups)
            for label in history.CLOCKS:
                lookup = {t["event"]: dict(i=t["i"], price=t["price"], side=t["side"], stop=t["stop"],
                                            first=t["targets"][0]) for t in groups[label]}
                assert len(lookup) == len(groups[label])
                output[label] = {}
                for key, original in old["periods"][name][label].items():
                    rows = snapshots(original["points"], lookup, exe)
                    assert all(grid[int(i)] == row["time"] for i, row in rows.items())
                    output[label][key] = dict(rows=rows, score=score(rows, original["trace"]), base=original["base"])
            print(name, sum(len(v["rows"]) for v in output["all"].values()), flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
