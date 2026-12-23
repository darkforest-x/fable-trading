"""Test fixed vs weekly M1-D membership on two adjacent native capital books.

Only already closed UTC turnover enters the roster. Restore each archived
event once, and run the original detector only for incremental eligible weeks.
"""

from __future__ import annotations

import gzip
import json
import platform
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import numpy as np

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


pay = r.scoped(b.pay, MODULE=MODULE)


def scan_counts(packets):
    return {
        n: {
            "decisions": sum(z["decisions"] for z in packets[n]["batches"]),
            "clips": sum("clipped" in z for z in packets[n]["batches"]),
            "emitted": sum(len(z["rows"]) for z in packets[n]["batches"]),
            "executable": len(rows),
            "room": sum(r.accepts(z) for z in rows),
        }
        for n, (_, _, rows) in mk.executable(packets).items()
    }


def fresh_frame(n, q, packet, prices):
    ready, excluded, rows = mk.executable({n: packet})[n]
    assert set(prices) == {row["symbol"] for row in rows}
    name = f"okx288-{n}-orders.json.gz"
    if (ROOT / name).exists():
        saved = read(name)
        assert saved["excluded"] == excluded
        book = saved["book"]
    else:
        book = r.ledger(q, ready, prices)
        _, changed = h.actual_charges(q, book, prices)
        assert not changed
        h.save(ROOT / name, {"book": book, "excluded": excluded})
    assert {v["event"] for v in book["tickets"] if not v["draw"]} == {
        row["event"] for row in rows
    }
    return e.m.prepare_year(q, ready, book, prices), book["alternative"]


def restore_frame(items, cache, reference, paths):
    frames = [e.z.frame(item, cache, e.m.rule.market) for item in items]
    group, px, grid, _ = w.combine(*frames) if len(frames) == 2 else frames[0]
    facts = e.m.features(group, cache, True)
    assert all(reference["facts"][k] == row for k, row in facts.items())
    existing = group, px, grid, facts
    paths.update(
        e.a.extract({"old": existing}, lambda _, t: cache[e.m.rule.window(t)][1])
    )
    return existing, [order for item in items for order in item[0]["alternative"]]


def screen(frames, paths, ranks):
    facts = {k: v for *_, part in frames.values() for k, v in part.items()}
    assert set(facts) == set(paths)
    by_id = {row["event"]: row for frame in frames.values() for row in frame[0][0]}
    original = w.feed.archived(w.ROOT, "okx60-prior-ranks.json.gz")["weekly"]
    meta = {}
    tags = {k: [] for k in facts}
    versions = set()
    for label, weeks, standard, strict in (
        ("old", original, *ARMS[:2]),
        ("weekly", ranks["weekly"], *ARMS[2:4]),
        ("fixed", ranks["fixed"], *ARMS[4:]),
    ):
        ver, baseline, meta[label] = w.gates(facts, weeks, by_id)
        v, flags, _ = e.a.masks(paths, baseline)
        versions.update([ver, v])
        for k, ls in flags.items():
            if "prior20" in ls:
                tags[k].append(standard)
            if "held20" in ls:
                tags[k].append(strict)
    (version,) = versions
    return (version, tags, {}), meta


def export(record, groups, total, meta, original):
    import csv
    import io
    from tempfile import TemporaryDirectory

    family = {
        v["symbol"]: ("original60" if v["symbol"] in original else "extension")
        for v in meta["weekly"].values()
    }
    for index, arm in enumerate(ARMS):
        scope = ("old", "weekly", "fixed")[index // 2]
        with TemporaryDirectory() as folder:
            r.scoped(w.export, ROOT=Path(folder))(
                record, groups, total, arm, meta[scope], family
            )
            with (Path(folder) / f"okx60-{arm}.csv").open(
                encoding="utf-8-sig", newline=""
            ) as fp:
                rows = list(csv.reader(fp))
        rows[0].extend(["rank_original", "rank_weekly", "rank_fixed"])
        for row in rows[1:]:
            assert 1 <= int(row[33]) <= 20
            row[35] = 1
            row.extend(
                meta[s][row[30]]["rank"] or "" for s in ("old", "weekly", "fixed")
            )
        txt = io.StringIO()
        csv.writer(txt).writerows(rows)
        value = txt.getvalue().encode("utf-8-sig")
        path = ROOT / f"okx288-{arm}.csv"
        if path.exists():
            assert path.read_bytes() == value
        else:
            path.write_bytes(value)


def settle(payload):
    import nautilus_trader
    import pandas as pd

    from . import m1d_annual_inputs as ai
    from . import m1d_annual_scan as sc

    cfg = config()
    prior = json.loads((b.ROOT / "summary.json").read_text())
    versions = [
        platform.python_version(),
        np.__version__,
        pd.__version__,
        nautilus_trader.__version__,
    ]
    assert versions == prior["versions"]
    docs = read(ai.INPUTS)
    packets = read(sc.SCAN)["packets"]
    ranks = read(RANKS)

    def cache(name, proof):
        data = {(s, i, j): (src, np.asarray(x)) for s, i, j, src, x in payload[name]}
        assert w.checks(data) == docs[proof]
        return data

    old = cache("old", "prior")
    tail = cache("tail", "tail")
    source = w.feed.archived(e.a.ROOT, "okx60-accounts.json.gz")["record"]
    previous = b.read("okx288-accounts.json.gz")["record"]
    paths, frames, receipts = {}, {}, {}
    pairs = e.a.existing()
    for n in HALVES:
        q = docs[n]["period"]
        assert q["versions"] == versions
        assert q["costs"] == [e.c.MAKER, e.c.TAKER, e.c.SLIP]
        assert q["risk"] == cfg["risk"] == [e.c.CAPITAL, e.c.SLOTS, e.c.RISK, e.c.CAP]
        frame, alts = restore_frame(pairs[n], old, source, paths)
        if n == "primary":
            other, alt = restore_frame([ai.tails()], tail, previous, paths)
            frame = w.combine(frame, other)
            alts += alt
        prices = {s: np.asarray(x) for s, x in payload[n].items()}
        fresh, alt = fresh_frame(n, q, packets[n], prices)
        paths.update(
            e.a.extract(
                {n: fresh}, lambda _, ticket, prices=prices: prices[ticket["symbol"]]
            )
        )
        frames[n] = w.combine(frame, fresh)
        receipts[n] = {"book": {"alternative": alts + alt}}
    gating, meta = screen(frames, paths, ranks)
    assert gating[0] == source["version"] == previous["version"]
    total, record, groups, curves = r.scoped(w.evaluate, LABELS=ARMS)(frames, gating)
    halves = {}
    for n in HALVES:
        for tag in ARMS[:2]:
            assert record["accounts"][n][tag] == source["accounts"][n][tag]
        halves[n] = r.scoped(h.summarize, ARMS=ARMS)(
            (n,), groups, record["accounts"], curves
        )
        for row in halves[n].values():
            row["pass"] = w.half_pass(row)
    for tag, ref in (("weekly", "combined"), ("held_weekly", "held_combined")):
        assert (
            record["accounts"]["primary"][tag] == previous["accounts"]["primary"][ref]
        )
        assert halves["primary"][tag] == prior["total"][ref]
    passes = {
        tag: all(tab[tag]["pass"] for tab in [total, *halves.values()]) for tag in ARMS
    }
    audit = w.x.details(total, frames, receipts, record)
    export(record, groups, total, meta, set(b.j.roster(cfg)))
    h.save(
        ROOT / "okx288-accounts.json.gz",
        {"record": record, "events": meta, "subbars": paths},
    )
    out = {
        "code": subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip(),
        "parent": cfg["summary"],
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "total": total,
        "halves": halves,
        "passed": passes,
        "checks": scan_counts(packets),
        "exit_audit": audit,
        "versions": versions,
        "vectorbt": gating[0],
        "training_eligible": False,
        "production_eligible": False,
        "files": {
            f.name: o.sha(f)
            for f in [ROOT / "config.json", *sorted(ROOT.glob("okx288-*"))]
        },
        "sources": {
            **prior["sources"],
            **{
                p.name: o.sha(p)
                for p in map(Path, (__file__, ai.__file__, sc.__file__))
            },
        },
    }
    path = ROOT / "summary.json"
    out = json.loads(gzip.decompress(e.c.pack(out)))
    if path.exists():
        stored = json.loads(path.read_text())
        assert all(
            stored[k] == v for k, v in out.items() if k not in ("code", "created_utc")
        )
    else:
        path.write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")


def run():
    from . import m1d_annual_inputs as ai
    from . import m1d_annual_scan as sc

    config()
    client = w.d.audit.base.History()
    ranks = (
        read(RANKS)
        if (ROOT / RANKS).exists()
        else roster(preceding(client, {}), retired({}))
    )
    additions, arcs = zip(*(incremental(ranks, n) for n in HALVES))
    assert not any(arcs[1].values())
    markets = [mk.Market(q) for q in additions]
    with ThreadPoolExecutor(2) as pool:
        original = pool.submit(ai.restore, client)
        for market in markets:
            market.rest = client
            warm = pool.submit(market.run, "warm")
            market.run("months")
            count, total = warm.result()
            windows = mk.scan_windows(market)
            if count != total or mk.checked(market, windows)[0] != len(windows):
                raise ValueError(market.errors)
        packets = sc.replay(markets, sc.retired(arcs[0]))
        rates = []
        for n, market in zip(HALVES, markets):
            ai.feed(market, packets[n])
            rates.append(ai.rates(market, packets[n]))
        pay(ai.prepare(markets, rates, *original.result()))


if __name__ == "__main__":
    if sys.argv[1:] == ["settle"]:
        settle(json.loads(gzip.decompress(sys.stdin.buffer.read())))
    else:
        run()
