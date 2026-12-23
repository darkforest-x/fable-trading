"""Read only verified closed OKX history for the locked weekly M1-D study.

The Swift engine uses native H4/H1 before the 5-minute prefix. The prefix
includes a delayed quote which the detector cannot see. No disk bar cache.
"""

from __future__ import annotations

import subprocess
import zipfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone

import numpy as np

from . import m1d_weekly_entry as base

w, h, r, o = base.w, base.h, base.r, base.o
DAY = w.DAY
REF = w.d.REFERENCE
DATA = h.data


def jobs(roster):
    """Use a frozen weekly rank plus the original listing warmup, never subsequent TP."""
    source = base.template()
    eligible = sorted(roster["new"])
    first = {
        s: {
            k: (roster["names"][s] + step - 1) // step * step
            for k, step in DATA.STEPS.items()
        }
        for s in eligible + [REF]
    }
    table, unavailable, missing = [], [], {}
    for original in source["schedule"]:
        b = deepcopy(original)
        ranked = {
            s for s, (rank, _) in roster["weekly"][b["week"]].items() if rank <= 20
        }
        warmed = set(h.earlier.capacity.available(first, b["start"]))
        active = set(eligible) & ranked & warmed
        missing[b["week"]] = sorted(set(eligible) & ranked - warmed)
        table.append((b, active))
        if not active:
            unavailable.append([b["week"], b["monday"]])
    names = sorted(set.union(*(active for _, active in table)))
    active_weeks = {
        s: sorted({b["week"] for b, active in table if s in active}) for s in names
    }
    schedule = []
    for b, active in table:
        if not active:
            continue
        b["missing"] = sorted(set(names) - active)
        schedule.append(b)
    left, right = source["windows"]["prior"]
    q = {
        k: deepcopy(source[k])
        for k in ("minimum_stop", "windows", "versions", "risk", "costs")
    }
    q.update(
        first={s: first[s] for s in names},
        symbols=names,
        schedule=schedule,
        active_weeks=active_weeks,
        warmup_exclusions=missing,
        empty_jobs=unavailable,
        spans={
            s: {
                "left": max(left, r.ctx.p.ready(first[s]["5m"])),
                "end": right,
                "first_week": min(b["start"] for b, a in table if s in a),
            }
            for s in names
        },
    )
    return q


def merged(intervals):
    out = []
    for left, right in sorted(intervals):
        if not out or out[-1][1] < left:
            out.append([left, right])
        else:
            out[-1][1] = max(out[-1][1], right)
    return out


def ranges(q):
    out = defaultdict(list)
    for b in q["schedule"]:
        warm = h.earlier.capacity.warm_starts(b["start"])
        for s in [REF, *q["symbols"]]:
            if s in b["missing"]:
                continue
            out[s, "5m"].append((warm["5m"], b["cutoff"] + o.FIVE))
            for period in ("1H", "4H"):
                out[s, period].append((warm[period], warm["5m"]))
    return {key: merged(v) for key, v in out.items()}


def months(left, end):
    """Public monthly files start at local UTC+8 midnight."""
    offset = 8 * 3600000
    return list(h.funding.months(left + offset, end - 1 + offset))


def boundary(month):
    y, m = map(int, month.split("-"))

    def edge(a, b):
        return (
            int(datetime(a, b, 1, tzinfo=timezone.utc).timestamp() * 1000) - 8 * 3600000
        )

    return edge(y, m), edge(y + int(m == 12), 1 if m == 12 else m + 1)


def local_or_native(client, s, k, left, right):
    frame = DATA.local(s, k, left, right)
    if frame is None:
        frame = DATA.api(client, s, k, left, right)
    DATA.check(frame[0], left, right, DATA.STEPS[k])
    return frame


class Market:
    def __init__(self, q):
        self.q = q
        self.windows = ranges(q)
        self.rest = w.d.audit.base.History()
        self.static = w.d.audit.base.History()
        self.done = {}
        self.errors = {}

    def tasks(self, kind):
        names = set()
        for (s, k), times in self.windows.items():
            for a, b in times:
                if kind == "warm" and k != "5m":
                    names.add((s, k, a, b))
                if kind == "months" and k == "5m":
                    names.update((s, m) for m in months(a, b) if m <= "2026-11")
        return sorted(names)

    def run(self, kind, tasks=None, workers=5):
        todo = self.tasks(kind) if tasks is None else tasks

        def get(key):
            k = (kind, *key)
            if k in self.done:
                return
            try:
                if kind == "months":
                    value = w.d.zip_five(self.static, *key)
                elif kind == "warm":
                    value = local_or_native(self.rest, *key)
                elif kind == "fees":
                    value = w.d.one_rate(key)
                else:
                    raise ValueError(kind)
                self.done[k] = value
                self.errors.pop(k, None)
            except (
                AssertionError,
                KeyError,
                ValueError,
                RuntimeError,
                OSError,
                subprocess.CalledProcessError,
                zipfile.BadZipFile,
            ) as exc:
                self.errors[k] = repr(exc)[:300]

        with ThreadPoolExecutor(workers) as pool:
            list(pool.map(get, todo))
        return sum((kind, *k) in self.done for k in todo), len(todo)


def piece(market, sym, a, b):
    """Resolve missing partial archive months by the same native M5 endpoint."""
    labels = months(a, b)
    chunks = {}
    for label in labels:
        key = "months", sym, label
        if key in market.done:
            chunks[(sym, label)] = market.done[key]
        else:
            lo, hi = boundary(label)
            x, src = local_or_native(market.rest, sym, "5m", max(a, lo), min(b, hi))
            chunks[(sym, label)] = (x, src, "native", np.asarray([], dtype=np.int64))
    return chunks


def verify(market, s, a, b):
    """Native M15 coverage plus direct M5 pages on both ends and every disputed bar."""
    from types import SimpleNamespace

    chunks = piece(market, s, a, b)
    end = b // o.QUARTER * o.QUARTER
    start = (a + o.QUARTER - 1) // o.QUARTER * o.QUARTER
    quotes = DATA.api(market.rest, s, "15m", start, end)
    DATA.check(quotes[0], start, end, o.QUARTER)

    def direct(name, period):
        assert name == s and period == "15m"
        return quotes

    proxy = SimpleNamespace(
        bounds={(s, "5m"): (a, b)},
        chunks=chunks,
        months=sorted(chunks),
        client=market.rest,
        checked={},
    )
    x, audit = r.scoped(w.d.finish_five, read_file=direct)(proxy, s)
    assert not audit["residual_m15_diffs"], (s, a, b, audit["residual_m15_diffs"][:4])
    audit["archives"] = [
        [key[1], chunk[1], chunk[2]] for key, chunk in sorted(chunks.items())
    ]
    return x, audit


def checked(market, periods):
    def do(bounds):
        s, a, b = bounds
        key = "checked", s, a, b
        if key not in market.done:
            try:
                market.done[key] = verify(market, s, a, b)
                market.errors.pop(key, None)
            except (AssertionError, KeyError, ValueError, OSError, IndexError) as exc:
                market.errors[key] = repr(exc)[:300]

    with ThreadPoolExecutor(5) as pool:
        list(pool.map(do, periods))
    return sum(("checked", *p) in market.done for p in periods), len(periods)


def scan_windows(market):
    return [
        (s, a, b)
        for (s, k), intervals in market.windows.items()
        if k == "5m"
        for a, b in intervals
    ]


def historical_ton(q, roster):
    """Audit only the two ranked weeks of TON, under the archived membership rule."""
    import io

    sym = "TON-USDT-SWAP"
    assert roster["retired_top"] == [sym]
    files = base.t.inventory(base.t.config())[sym]
    selected = sorted(
        (month, f, size) for month, f, size in files if month >= "2026-04"
    )
    assert [m for m, _, _ in selected] == ["2026-04", "2026-05", "2026-06"]
    pieces = []
    for _, f, size in selected:
        assert f.stat().st_size == size
        with zipfile.ZipFile(f) as z:
            (member,) = z.namelist()
            body = z.read(member)
            assert all(
                row.startswith(sym.encode() + b",") and row.endswith(b",1")
                for row in body.splitlines()[1:]
            )
            pieces.append(
                np.loadtxt(
                    io.BytesIO(body),
                    delimiter=",",
                    skiprows=1,
                    usecols=[8, 1, 2, 3, 4, 5],
                )
            )
    rows = np.vstack(pieces)
    left = int(rows[0, 0])
    end = int(rows[-1, 0]) + 60000
    DATA.check(rows, left, end, 60000)
    context = deepcopy(q)
    context.update(
        symbols=[sym],
        first={sym: {k: left for k in DATA.STEPS}},
        schedule=[
            b
            for b in context["schedule"]
            if roster["weekly"][b["week"]].get(sym, [99])[0] <= 20
        ],
    )
    for b in context["schedule"]:
        assert b["cutoff"] + o.FIVE <= end
        assert left <= h.earlier.capacity.warm_starts(b["start"])["4H"]
        b["missing"] = []
    assert len(context["schedule"]) == 3
    bars = {}
    for k, step in DATA.STEPS.items():
        assert left % step == 0
        size = step // 60000
        bars[sym, k] = (
            w.d.traded_bars(rows[: len(rows) // size * size], size),
            "OKX retired minute archive",
        )
    return context, bars


def pack_charts(market):
    import hashlib

    checks = []
    book = {}
    for (sym, k), periods in sorted(market.windows.items()):
        parts = []
        for a, b in periods:
            key = ("checked", sym, a, b) if k == "5m" else ("warm", sym, k, a, b)
            data, audit = market.done[key]
            DATA.check(data, a, b, DATA.STEPS[k])
            checks.append(
                [
                    sym,
                    k,
                    a,
                    b,
                    audit,
                    hashlib.sha256(data.astype("<f8").tobytes()).hexdigest(),
                ]
            )
            parts.append(data)
        x = np.vstack(parts)
        assert (np.diff(x[:, 0]) > 0).all()
        book[sym, k] = x, "Verified OKX"
    return book, checks


def replay(market):
    build, desk, paper = o.load_adapter()
    q = market.q
    assert q["minimum_stop"] == paper.MIN_STOP_FRACTION
    roster = base.read(base.RANKS)
    book, checks = pack_charts(market)
    audit, retired = historical_ton(q, roster)
    context = {"current": deepcopy(q), "retired": audit}
    books = {
        "current": book,
        "retired": {**{k: v for k, v in book.items() if k[0] == REF}, **retired},
    }
    names = {}
    for n, part in context.items():
        names[n] = list(part["symbols"])
        part["symbols"] = [REF, *part["symbols"]]
        h.stamp(r.memory(desk, books[n]), part)
    file = "okx288-scan.json.gz"
    if (base.ROOT / file).exists():
        packets = base.read(file)["packets"]
    else:
        packets = h.scan(context, books, build, desk)
        for n, packet in packets.items():
            w.x.strip_benchmark({n: packet}, names[n])
    for n, item in packets.items():
        assert names[n] == item["symbols"]
        for b, job in zip(item["batches"], context[n]["schedule"]):
            assert b["feed_sha"] == job["feed_sha"]
            assert all(
                roster["weekly"][b["week"]][row["symbol"]][0] <= 20 for row in b["rows"]
            )
    h.save(
        base.ROOT / file,
        {
            "packets": packets,
            "checks": checks,
            "inputs": q,
            "unusable_archives": [
                [s, month]
                for kind, s, month in [k for k in market.errors if k[0] == "months"]
            ],
        },
    )
    return packets


def executable(packets):
    output = {}
    for n, packet in packets.items():
        live, excluded = base.e.m.rule.parent.upper.quote.lb.executable(packet)
        rows = base.e.m.rule.parent.sample("prior", live["batches"], -1)
        for row in rows:
            base.e.m.rule.parent.upper.verify(
                row, *live["windows"]["prior"], live["minimum_stop"]
            )
        output[n] = (live, excluded, rows)
    return output
