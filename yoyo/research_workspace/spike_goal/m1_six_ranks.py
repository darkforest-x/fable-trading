"""Extend only missing pre-week turnover ranks, without trading the reference universe."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal

from . import m1_six_inputs as si
from . import m1d_prior_turnover as rv

f, o, DAY = si.f, si.o, si.DAY


def requests():
    names = f.a.read(f.a.RANKS)["names"]
    old = set(f.w.feed.config()["symbols"])
    wide = old | set(f.config()["extra"])
    assert len(old) == 60 and len(wide) == 82 and wide <= names.keys()
    for roster, a, b in (
        (old, "2020-02-10", "2022-05-30"),
        (wide, "2026-11-23", "2026-12-21"),
    ):
        start, end = map(o.millis, [a, b])
        for s in sorted(roster):
            if names[s] < end:
                yield (s, start, end), max(start, names[s] // DAY * DAY)


def weeks(tasks=None):
    if tasks is None:
        client = si.d.audit.base.History()
        with ThreadPoolExecutor(5) as pool:
            tasks = {
                (s, a, b): pool.submit(si.feed.history, client, s, "1Dutc", lo, b)
                for (s, a, b), lo in requests()
            }
    previous, current = si.b.ranks()
    full = {**previous, **{k: v for k, v in current.items() if k >= "2025-12-01"}}
    assert set(tasks) == set(dict(requests()))
    extended, checks = {}, {}
    for left, right in sorted({(a, b) for s, a, b in tasks}):
        daily = {}
        for (s, a, b), task in tasks.items():
            if (a, b) != (left, right):
                continue
            rows = task.result()
            daily[s] = {int(v[0]): v[7] for v in rows}
            assert len(daily[s]) == len(rows) and all(v[-1] == "1" for v in rows)
            assert max(daily[s]) == right - DAY and min(daily[s]) >= left
            assert all(
                Decimal(v).is_finite() and Decimal(v) >= 0 for v in daily[s].values()
            )
        for stamp in range(left + 7 * DAY, right + 1, 7 * DAY):
            week = datetime.fromtimestamp(stamp / 1000, timezone.utc).date().isoformat()
            values = rv.ranked(daily, week)
            if week in full:
                checks[week] = [
                    s
                    for s in si.CORE
                    if values[s][0] == full[week][s][0]
                    and Decimal(values[s][1]) == Decimal(full[week][s][1])
                ]
                assert len(checks[week]) == 2, (week, checks[week])
            else:
                full[week] = extended[week] = values
    assert all(s in v for v in full.values() for s in si.CORE)
    assert len(full) == len(range(o.millis("2020-02-17"), si.END, 7 * DAY))
    return full, {
        "overlap": checks,
        "extensions": extended,
        "base_60": len(previous),
        "base_82": len(current),
        "original_rank_source": o.sha(f.a.ROOT / f.a.RANKS),
    }
