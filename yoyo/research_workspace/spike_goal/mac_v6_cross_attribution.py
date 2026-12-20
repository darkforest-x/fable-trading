"""Explain the weekly cross calendar by disjoint blocks of archived reservations.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_cross_attribution <directory>
The eligibility and final-release cuts are retrospective accounting evidence.
No block boundary or order result is used to recommend a future invitation.
"""
from concurrent.futures import ThreadPoolExecutor
import gzip
from math import expm1, fsum, isclose, log, log1p
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_room_blocks as blocks
from . import mac_v6_week_cross_grid as calendar

m, h, panel = calendar.m, calendar.h, calendar.panel
SOURCE = m.p.ROOT/"exp-spike-mac-v6-week-cross-grid-okx26-20261220-v1"/"okx26-mac-v6-week-cross-grid.json.gz"
SHA = "feff4e29e843d73ad2d7de90061e12eb54199197e8d4d81cfcecbf6bb132e88a"
FIELDS = ("direct", "restored", "displaced", "sizing")
COLUMNS = (*FIELDS, "orders", "wins", "supplements", "supplement_wins", "restored_n", "displaced_n")


def contribution(row, net):
    """Convert a removal audit to an addition. Scale all four terms by inverse log mean."""
    base, expanded = row["after"], row["before"]
    assert min(base, expanded) > 0.
    factor = log1p((expanded-base)/base)/(expanded-base) if base != expanded else 1./base
    values = [-row[k]*factor for k in ("direct", "lost", "added", "sizing")]
    assert isclose(fsum(values), log(expanded/base), abs_tol=1.e-9)
    selected = {k for k, v in row["decisions"].items() if v["status"] == "funded"}
    assert isclose(-row["direct"], fsum(net[k]*row["decisions"][k]["risk"] for k in sorted(selected)),
                   abs_tol=1.e-7)
    assert len(selected)+row["lost_count"]-row["added_count"] == -row["delta_trades"]
    return [*values, -row["delta_trades"], -row["delta_wins"], len(selected),
            sum(net[k] > 0 for k in selected), row["lost_count"], row["added_count"]]


def reconcile(original, expanded, pieces):
    """Omitted unchanged blocks have a growth ratio of one and zero count differences."""
    assert original.keys() == expanded.keys() and all(p.keys() == original.keys() for p in pieces)
    result, errors = {}, []
    for key in sorted(original):
        a, b = original[key], expanded[key]
        assert (a["slots"], a["scale"]) == (b["slots"], b["scale"])
        assert not a["insolvent"] and not b["insolvent"]
        rows = [piece[key] for piece in pieces]
        sums = [fsum(t[i] for t in rows) if i < 4 else sum(t[i] for t in rows) for i in range(len(COLUMNS))]
        assert sums[4:6] == [b[f]-a[f] for f in ("trades", "win")]
        total = log(b["end"]/a["end"])
        residual = fsum(sums[:4])-total
        errors.append(abs(residual))
        # Preserve the failed relative check. Near zero, also compare in original USDT.
        cash_error = b["end"]*expm1(residual)
        assert errors[-1] < 1.e-8 or abs(cash_error) < 1.e-10, (key, errors[-1], cash_error)
        effects = [fsum(t[:4]) for t in rows]
        best = max(range(len(rows)), key=effects.__getitem__, default=None)
        worst = min(range(len(rows)), key=effects.__getitem__, default=None)
        result[key] = dict(zip(COLUMNS, sums), total=total, best=best, worst=worst,
                           residual=residual, cash_error=cash_error,
                           without_best=total-effects[best] if rows else total,
                           without_worst=total-effects[worst] if rows else total)
    return dict(max_error=max(errors), accounts=result)


def collect(folder, name, inputs, cross, original, seen):
    """Hash relative time and the original signed tape. Unpaid reservations still link offers."""
    calendar.prepare(folder, name, inputs, cross, original)
    packed = json.loads(gzip.decompress((folder/f"{name}.gz").read_bytes()))
    output, specs, tapes = {}, {}, {}
    with np.load(folder/f"{name}.npz", allow_pickle=False) as arrays:
        grid = arrays["grid"]
        for label in h.CLOCKS:
            rows, tape = packed[label]["rows"], arrays[label]
            proof = {r["event"]: dict(keep=r["event"] in original) for r in rows}
            assert all(v["keep"] != k.startswith(calendar.cross.PREFIX) for k, v in proof.items())
            affected = output[label] = []
            for group in blocks.partitions(rows):
                extra = [t["event"] for t in group if not proof[t["event"]]["keep"]]
                if not extra:
                    continue
                token, local, path = blocks.encode(group, tape, proof)
                if token not in seen:
                    specs[token], tapes[token] = local, path
                    seen.add(token)
                affected.append(dict(token=token, start=grid[group[0]["i"]],
                                     end=grid[max(r["last"] for r in group)], extra=extra))
            assert sum(len(v["extra"]) for v in affected) == sum(not v["keep"] for v in proof.values())
    job = folder/name
    job.mkdir()
    (job/"specs.gz").write_bytes(m.c.pack(specs))
    np.savez(job/"tapes.npz", **tapes)
    return output, job


def evaluate(job, runtime):
    if not json.loads(gzip.decompress((job/"specs.gz").read_bytes())):
        return {}
    subprocess.run([m.src.VBT, "-m", blocks.MODULE, "--blocks", job], check=True)
    data = json.loads(gzip.decompress((job/"output.gz").read_bytes()))
    assert data["runtime"] == runtime
    specs = json.loads(gzip.decompress((job/"specs.gz").read_bytes()))
    output = {}
    for token, rows in data["blocks"].items():
        net = {r["event"]: r["pnl"]["net"] for r in specs[token] if not r["keep"]}
        output[token] = {k: contribution(row, net) for k, row in rows.items()}
    print("computed", job.name, len(output), flush=True)
    return output


def main(root):
    target = root/"okx26-mac-v6-cross-attribution.json.gz"
    if target.exists():
        raise FileExistsError(target)
    raw = m.p.archive(SOURCE, SHA)
    cross = m.p.archive(calendar.SOURCE, calendar.SHA)
    past = calendar.previous.warm.past
    original = m.p.archive(past.SOURCE, past.SHA)
    earlier = m.p.archive(panel.ORIGINAL, panel.DIGEST)
    scan = m.p.archive(h.verify.FILE, h.verify.DIGEST)
    prior = {**earlier["periods"], **scan["periods"]}
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert raw["windows"] == cross["windows"] == original["windows"] == earlier["windows"]
    assert all(result[k] == raw[k] == cross[k] == original[k] == earlier[k] for k in ("risk", "versions", "costs"))
    assert raw["runtime"] == earlier["runtime"] == scan["runtime"]
    sources = dict(raw["sources"])
    for f in map(Path, (__file__, calendar.__file__, blocks.__file__, panel.__file__, h.__file__,
                        m.__file__, m.src.__file__, m.c.__file__)):
        assert sources.setdefault(f.name, m.o.sha(f)) == m.o.sha(f)
    result.update(sources=sources, inputs=[*raw["inputs"], SHA], windows=raw["windows"],
                  runtime=raw["runtime"], columns=COLUMNS, blocks={})
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(max_workers=2) as pool:
        folder, jobs, seen = Path(tmp), [], set()
        for name in h.NAMES:
            if name == h.prior.NAME:
                book, broad, market, grid, *_ = calendar.cross.core.shared.earliest(folder)
            else:
                base, _, broad, market, grid = start(name)
                book = m.policy.weeks.recover(base, broad, daily["periods"][name]["added"])
            inputs = book, broad, market, grid
            parts, job = collect(folder, name, inputs, cross, original["periods"][name]["records"], seen)
            result["periods"][name] = {l: dict(parts=parts[l]) for l in h.CLOCKS}
            print("prepared", name, len(seen), flush=True)
            jobs.append(pool.submit(evaluate, job, raw["runtime"]))
        for job in jobs:
            result["blocks"].update(job.result())
        assert result["blocks"].keys() == seen
    for n in h.NAMES:
        for l, row in result["periods"][n].items():
            pieces = [result["blocks"][r["token"]] for r in row["parts"]]
            row.update(reconcile(prior[n][l], raw["periods"][n][l], pieces))
            print(n, l, row["max_error"], flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
