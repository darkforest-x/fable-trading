"""Incremental annual OKX roster coverage. Scan no previously paid symbol-week.

Use raw OKX local confirmed minutes for retired symbols. Record any truncated
delisting week explicitly. Never infer a post-delisting quotation.
"""

from __future__ import annotations

import io
import zipfile
from copy import deepcopy

import numpy as np

from . import m1d_annual_roster as a

b, w, o, h, r, mk, t = a.b, a.w, a.o, a.h, a.r, a.mk, a.t
REF = mk.REF
SCAN = "okx288-scan.json.gz"


def archive_slice(s, files, lo, hi):
    rows = []
    for month, f, size in sorted(files):
        if not lo <= month <= hi:
            continue
        assert f.stat().st_size == size
        with zipfile.ZipFile(f) as z:
            (member,) = z.namelist()
            raw = z.read(member)
            if not all(
                line.startswith(s.encode() + b",") and line.endswith(b",1")
                for line in raw.splitlines()[1:]
            ):
                raise ValueError((s, month, "Wrong or unconfirmed minute"))
            rows.append(
                np.loadtxt(
                    io.BytesIO(raw),
                    delimiter=",",
                    skiprows=1,
                    usecols=[8, 1, 2, 3, 4, 5],
                )
            )
    x = np.vstack(rows)
    start, end = int(x[0, 0]), int(x[-1, 0]) + 60000
    mk.DATA.check(x, start, end, 60000)
    assert start % (4 * 3600000) == 0
    return x, start, end


def retired(names):
    manifest = t.inventory(t.config())
    jobs = a.initial()["schedule"]
    names = sorted(
        (s, {k for k, ls in names.items() if s in ls})
        for s in set().union(*map(set, names.values()))
    )
    materials = {}
    for s, weeks in names:
        schedule = deepcopy([b for b in jobs if b["week"] in weeks])
        lo = h.earlier.capacity.warm_starts(schedule[0]["start"])["4H"]
        hi = schedule[-1]["cutoff"] + o.FIVE
        months = mk.months(lo, hi)
        x, left, end = archive_slice(s, manifest[s], months[0], months[-1])
        assert left <= lo
        q = deepcopy(a.initial())
        cut = []
        for job in schedule:
            job["missing"] = []
            if job["cutoff"] + o.FIVE > end:
                new = (end - o.FIVE) // o.QUARTER * o.QUARTER
                assert new > job["start"] + (0 if job["monday"] else w.DAY)
                cut.append([job["week"], job["cutoff"], new, end])
                job["cutoff"] = new
        q.update(
            symbols=[s], schedule=schedule, first={s: {k: left for k in mk.DATA.STEPS}}
        )
        bars = {}
        for k, width in mk.DATA.STEPS.items():
            length = width // 60000
            data = w.d.traded_bars(x[: len(x) // length * length], length)
            mk.DATA.check(data, left, left + len(data) * width, width)
            bars[s, k] = (data, "OKX retired native minutes")
        materials[s] = (
            q,
            bars,
            {"start": left, "end": end, "truncation": cut, "months": months},
        )
    return materials


def replay(markets, materials):
    build, desk, paper = o.load_adapter()
    contexts = {}
    books = {}
    proof = {}
    sources = {}
    for key, market in zip(a.HALVES, markets):
        raw, digests = mk.pack_charts(market)
        contexts[key] = deepcopy(market.q)
        books[key] = raw
        proof[key] = digests
    reference = {k: z for k, z in books["preceding"].items() if k[0] == REF}
    for s, (q, bars, info) in sorted(materials.items()):
        books[s] = {**reference, **bars}
        sources[s] = info
        contexts[s] = deepcopy(q)
    names = {}
    for k, q in contexts.items():
        assert q["minimum_stop"] == paper.MIN_STOP_FRACTION
        names[k] = q["symbols"]
        q["symbols"] = [REF, *names[k]]
        for job in q["schedule"]:
            for field in ("clip_sha", "prefix_check", "feed_sha"):
                job.pop(field, None)
        h.stamp(r.memory(desk, books[k]), q)
    dest = a.ROOT / SCAN
    if dest.exists():
        packets = a.read(SCAN)["packets"]
    else:
        packets = h.scan(contexts, books, build, desk)
        for k, v in packets.items():
            w.x.strip_benchmark({k: v}, names[k])
    for k, q in contexts.items():
        item = packets[k]
        assert names[k] == item["symbols"] and len(q["schedule"]) == len(
            item["batches"]
        )
        for job, batch in zip(q["schedule"], item["batches"]):
            assert job["feed_sha"] == batch["feed_sha"]
            assert job.get("clip_sha") == batch.get("clip_sha")
            assert all(v["symbol"] not in job["missing"] for v in batch["rows"])
    h.save(
        dest,
        {
            "packets": packets,
            "checks": proof,
            "retired": sources,
            "inputs": {k: m.q for k, m in zip(a.HALVES, markets)},
        },
    )
    return packets
