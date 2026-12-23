"""Test fixed vs weekly M1-D membership on two adjacent native capital books.

Only already closed UTC turnover enters the roster. Restore each archived
event once, and run the original detector only for incremental eligible weeks.
"""

from __future__ import annotations

import json
from decimal import Decimal
from types import SimpleNamespace

from . import m1d_weekly_entry as b
from . import m1d_weekly_market as mk

w, h, r, e, o, t = b.w, b.h, b.r, b.e, b.o, b.t
ROOT = b.ROOT.parent / "exp-spike-m1d-annual-roster-okx288-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1d_annual_roster"
ARMS = ("prior20", "held20", "weekly", "held_weekly", "fixed", "held_fixed")
HALVES = ("preceding", "primary")
RANKS = "okx288-ranks.json.gz"
read = r.scoped(b.read, ROOT=ROOT)


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    previous = b.config()
    assert cfg["parent"] == b.ROOT.name and cfg["summary"] == o.sha(
        b.ROOT / "summary.json"
    )
    for k in (
        "risk",
        "fixed",
        "costs",
        "controls",
        "symbols",
        "gate",
        "turnover",
        "listing",
    ):
        assert cfg[k] == previous[k]
    assert tuple(cfg["arms"]) == ARMS
    assert cfg["dates_utc_exclusive"][1:] == previous["dates_utc_exclusive"]
    return cfg


def initial():
    return w.feed.archived(w.b.x.ROOT, "okx34-inputs.json.gz")["periods"]["second"]


def tables():
    return dict(zip(HALVES, [initial(), b.template()]))


def preceding(client, cache):
    active = b.read(b.RANKS)["names"]
    a, z = o.millis("2025-11-17"), o.millis("2026-05-25")

    def get(s):
        if active[s] > z - 7 * w.DAY:
            return []
        return w.feed.history(client, s, "1Dutc", a, z)

    w.feed.fill_map(cache, sorted(active), get, workers=5)
    return cache


def retired(cache):
    files = {
        s: [f for f in src if "2025-11" <= f[0] <= "2026-06"]
        for s, src in t.inventory(t.config()).items()
    }
    w.feed.fill_map(
        cache,
        sorted(s for s, q in files.items() if q),
        lambda s: t.collect((s, files[s])),
        workers=4,
    )
    return cache


def restricted(broad, names):
    """Re-rank only the pre-registered members using each week's previous seven UTC days."""
    return {
        s: [i, pair[1]]
        for i, (s, pair) in enumerate(
            sorted(
                ((s, p) for s, p in broad.items() if s in names), key=lambda z: z[1][0]
            ),
            1,
        )
    }


def roster(history, old):
    cfg = config()
    prior = b.read(b.RANKS)
    phases = tables()
    weeks = sorted({job["week"] for job in phases["preceding"]["schedule"]})
    assert len(weeks) == 27 and weeks[0] == cfg["freeze_utc"]
    assert weeks[-1] == min(prior["weekly"]) == "2026-05-25"
    assert set(history) == set(prior["names"]) and len(old) == 33
    days = {}
    for s, bars in history.items():
        amounts = {int(v[0]): v[7] for v in bars}
        assert len(amounts) == len(bars) and all(v[8] == "1" for v in bars)
        assert all(
            d % w.DAY == 0 and Decimal(x).is_finite() and Decimal(x) >= 0
            for d, x in amounts.items()
        )
        days[s] = amounts
    quoted = {}
    archive = {}
    known = t.ranking()["totals"]
    stats = {s: old[s][1] for s in sorted(old)}
    assert not any("error" in v for m in stats.values() for v in m.values())
    for week in weeks:
        stamp = o.millis(week)
        vals = {}
        for s, born in sorted(prior["names"].items()):
            if born > stamp - 7 * w.DAY:
                continue
            val = t.weekly(days[s], stamp)
            if val is None:
                raise ValueError((week, s, "Missing historical daily amounts"))
            vals[s] = str(val)
        quoted[week] = vals
        extra = {
            s: str(v)
            for s, (_, _, days0) in sorted(old.items())
            if s != "SPACEX-USDT-SWAP" and (v := t.weekly(days0, stamp)) is not None
        }
        if week in known:
            assert extra == {
                s: v for s, v in known[week].items() if s != "SPACEX-USDT-SWAP"
            }
        archive[week] = extra
    original = set(b.j.roster(cfg))
    earlier = b.rank_weeks(quoted, archive, original)
    assert earlier[weeks[-1]] == prior["weekly"][weeks[-1]]
    annual = {**earlier, **prior["weekly"]}
    original_ranks = w.feed.archived(w.ROOT, "okx60-prior-ranks.json.gz")["weekly"]
    for week, broad in annual.items():
        rebuilt = restricted(broad, original)
        assert set(rebuilt) == set(original_ranks[week]), week
        for s, (idx, amount) in rebuilt.items():
            i, v = original_ranks[week][s]
            assert i == idx and Decimal(v) == Decimal(amount), (s, week, amount, v)
    anchor = [s for s, (i, _) in earlier[weeks[0]].items() if i <= 60]
    assert len(set(anchor)) == 60
    fixed = {k: restricted(a, set(anchor)) for k, a in annual.items()}
    assert set(fixed) == {job["week"] for q in phases.values() for job in q["schedule"]}
    record = {
        "weekly": annual,
        "fixed": fixed,
        "anchor": anchor,
        "retired": {**archive, **prior["retired"]},
        "checks": stats,
        "days": sum(map(len, days.values())),
        "names": prior["names"],
    }
    h.save(ROOT / RANKS, record)
    return record


def incremental(ranks, n):
    """Union of previously unscanned roster slots. Never skip an earlier eligible close."""
    table = tables()[n]
    original = set(b.j.roster(config()))
    new, archive = {}, {}
    for k in sorted({z["week"] for z in table["schedule"]}):
        top = {
            label: {s for s, (idx, _) in ranks[label][k].items() if idx <= 20}
            for label in ("weekly", "fixed")
        }
        names = (top["weekly"] | top["fixed"]) - original
        if n == "primary":
            names -= top["weekly"]
        old = {
            s
            for s in names
            if s not in ranks["names"] or ranks["names"][s] > o.millis(k) - 7 * w.DAY
        }
        new[k] = {s: [1, None] for s in sorted(names - old)}
        archive[k] = sorted(old)
    add = sorted(set().union(*(set(row) for row in new.values())))
    if not add:
        return None, archive
    proxy = SimpleNamespace(template=lambda: table)
    jobs = r.scoped(mk.jobs, base=proxy)(
        {"names": ranks["names"], "weekly": new, "new": add}
    )
    return jobs, archive
