"""Backcast the exact prior exit plans on the original 26-swap historical cohort.

Use earlier observed ranks and fee prints, never pool the two different
universes. Each arm's entry identities are known before constructing exits.
"""

from __future__ import annotations

import gzip
import json
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import m1_four_exits as x

c, u, b, j, f, o = x.c, x.u, x.b, x.j, x.f, x.o
ROOT = x.ROOT.parent / "exp-spike-m1-four-backward-okx26-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1_four_backward"
send = j.r.scoped(b.send, MODULE=MODULE)
NAMES = f.NAMES[:3]


def config():
    q = json.loads((ROOT / "config.json").read_text())
    assert q["parent_hash"] == o.sha(x.ROOT / "summary.json")
    previous = json.loads((x.ROOT / "summary.json").read_text())
    parent = json.loads((x.ROOT / "config.json").read_text())
    assert all(q[k] == parent[k] for k in ("risk", "entries", "controls", "costs"))
    assert q["dates"] == f.config()["dates"][:4]
    for tag in q["entries"]:
        assert set(q["plans"][tag]) == {"baseline", "family", "common"}
        for mode, plan in q["plans"][tag].items():
            assert plan == previous["lock"][tag]["plans"][mode]
    return q, previous


def inputs(q):
    parts = b.old_parts()[0]
    facts = f.read("okx82-development-records.json.gz")["features"]
    data = {}
    for n in NAMES:
        rows = [
            v
            for z in parts[n]
            for v in z[1][0]
            if any(b.qualifies(v, facts[v["event"]], p) for p in q["entries"].values())
        ]
        ids = {v["event"] for v in rows}
        tickets, meta, fees, alt = [], {}, {}, {}
        for book, (_, ts), charges, _ in parts[n]:
            for t in ts:
                if t["event"] in ids:
                    s = t["symbol"]
                    tickets.append(t)
                    meta[u.cap.key(t)] = book["instruments"][s]
                    assert (
                        fees.setdefault(s, charges[s])["ticks"] == charges[s]["ticks"]
                    )
            alt.update(
                {u.cap.key(t): t for t in book["alternative"] if t["event"] in ids}
            )
        assert len(rows) == len(ids) and len(meta) == len(tickets)
        data[n] = (rows, tickets, meta, fees, alt, parts[n][0][0]["window"])
    return data, facts


def warm():
    q, _ = config()
    data, _ = inputs(q)
    keys = {u.span(t) for packet in data.values() for t in packet[1]}
    m = f.mk.Market(
        f.tr.periods({"symbols": f.config()["extra"]}, f.a.read(f.a.RANKS))[0]
    )
    m.run("months", sorted({(s, mo) for s, i, e in keys for mo in f.mk.months(i, e)}))
    return f.old_marks(m, keys)


def settle(n, jobs, q, pool):
    path = ROOT / f"okx26-{n}-legs.json.gz"
    checks = [
        [s, d, k, len(ts), f.digest(np.column_stack([times, a, rates]))]
        for s, d, k, ts, ix, times, a, rates in jobs
    ]
    if path.exists():
        saved = json.loads(gzip.decompress(path.read_bytes()))
        assert (
            saved["checks"] == checks
            and saved["adapter"] == o.sha(Path(u.__file__))
            and saved["config"] == o.sha(ROOT / "config.json")
        )
        return saved
    # Common native receipt grid allows the same first-leg identity audit on every contract.
    work = [
        (job, p, [v for v in q["extensions"] if p != "fee" or v])
        for p in q["protect"]
        for job in jobs
    ]
    out = {
        "checks": checks,
        "adapter": o.sha(Path(u.__file__)),
        "config": o.sha(ROOT / "config.json"),
        "main": [],
        "other": [],
    }
    for main, other in pool.map(u.settle, sorted(work, key=lambda z: -len(z[0][4]))):
        out["main"].extend(main)
        out["other"].extend(other)
    f.h.save(path, out)
    return out


def run(old):
    q, previous = config()
    assert b.engines() == previous["versions"]
    data, facts = inputs(q)
    weeks, _ = b.ranks()
    dataset = {}
    with ProcessPoolExecutor(max_workers=5) as pool:
        for n in NAMES:
            frame, alt, jobs = u.prepare(data[n], old, {}, facts, weeks)
            records = settle(n, jobs, q, pool)
            index = x.indexed(frame, alt, records, q)
            assert index[0] == previous["vectorbt"]
            dataset[n] = (frame, index)
            print(n, len(records["main"]), flush=True)
    results = {}
    out = []
    for label in [*NAMES, "pooled"]:
        group = dataset if label == "pooled" else {label: dataset[label]}
        results[label] = {}
        for tag, entry in q["entries"].items():
            trials = {}
            for mode, plan in q["plans"][tag].items():
                row = x.summarize(group, entry, plan, q)
                if mode != "baseline":
                    row["increment"] = x.draw_difference(trials["baseline"], row, q)
                trials[mode] = row
                out.append(
                    dict(
                        period=label,
                        path=tag,
                        mode=mode,
                        **x.small(row["stats"]),
                        stress_net=row["stress"]["net"],
                    )
                )
            results[label][tag] = trials
    import csv
    import io

    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(out[0]))
    writer.writeheader()
    writer.writerows(out)
    path = ROOT / "okx26-results.csv"
    raw = buffer.getvalue().encode("utf-8-sig")
    if path.exists():
        assert path.read_bytes() == raw
    else:
        path.write_bytes(raw)
    record = {
        "code": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "versions": b.engines(),
        "vectorbt": previous["vectorbt"],
        "parent": q["parent_hash"],
        "periods": results,
        "sources": {
            p.name: o.sha(p)
            for p in map(
                Path, (__file__, u.__file__, x.__file__, x.alloc.__file__, b.__file__)
            )
        },
        "files": {
            p.name: o.sha(p)
            for p in [ROOT / "config.json", *sorted(ROOT.glob("okx26-*"))]
        },
        "training_eligible": False,
        "production_eligible": False,
    }
    path = ROOT / "summary.json"
    record = json.loads(gzip.decompress(c.pack(record)))
    if path.exists():
        saved = json.loads(path.read_text())
        assert all(
            saved[k] == v for k, v in record.items() if k not in ("code", "created_utc")
        )
    else:
        path.write_text(json.dumps(record, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    if sys.argv[1:] == ["evaluate"]:
        j.r.scoped(b.receive, develop=run)()
    else:
        send(warm())
