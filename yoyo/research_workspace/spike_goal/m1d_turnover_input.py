"""OKX public history for the fixed 60-contract test. Keep OHLC in memory only."""

from __future__ import annotations

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import numpy as np

from . import m1d_btc_hour as b

o, d, h, m = b.o, b.d, b.h, b.m
ROOT = b.ROOT.parent / "exp-spike-m1d-prior-turnover-okx60-20261223-v1"
FUND = "https://www.okx.com/api/v5/public/funding-rate-history"
DAY = d.data.DAY


def config():
    q = json.loads((ROOT / "config.json").read_text())
    for path in (m.ROOT, b.x.ROOT, b.ROOT):
        assert q["parents"][path.name] == o.sha(path / "summary.json")
    assert q["old"] == m.prior("inputs")["periods"]["first"]["symbols"]
    assert q["other"] == d.config()["symbols"]
    assert q["symbols"] == sorted(set(q["old"]) | set(q["other"]))
    assert len(q["symbols"]) == 60
    return q


def history(client, symbol, bar, left, end):
    """Pull closed rows with strict cursor progress. Never pad a missing date."""
    rows = []
    cursor = end
    while cursor > left:
        raw = d.data.fetch(
            client,
            d.data.ENDPOINT,
            {"bar": bar, "instId": symbol, "after": int(cursor), "limit": 300},
        )
        assert all(v[8] == "1" and int(v[0]) < cursor for v in raw)
        rows.extend(v for v in raw if int(v[0]) >= left)
        cursor = int(raw[-1][0])
        if len(raw) < 300:
            break
    return rows[::-1]


def quarter(feed, s):
    """Verify the overlap in the existing native M15 archive before appending the API tail."""
    a, z = feed.bounds[s, "5m"]
    a = (a + o.QUARTER - 1) // o.QUARTER * o.QUARTER
    local, src = d.read_file(s, "15m")
    p = local[local[:, 0] >= a]
    edge = int(p[-1, 0])
    chunk = history(feed.client, s, "15m", edge, z)
    y = np.asarray([row[:6] for row in chunk], dtype=float)
    assert np.array_equal(p[-1, :5], y[0, :5]), s
    ref = np.vstack([p[:-1], y])
    d.data.check(ref, a, z, o.QUARTER)
    return ref, src + " + OKX history-candles 15m"


def fill_map(work, keys, func, workers=4):
    def do(k):
        if k not in work:
            work[k] = func(k)

    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(do, keys))
    return len(work)


def daily(client, s):
    """Read confirmed UTC daily quote amounts only. No asset price enters the rank."""
    a, z = o.millis("2024-05-13"), o.millis("2026-12-01")
    rows = history(client, s, "1Dutc", a, z)
    vals = {int(row[0]): row[7] for row in rows}
    assert len(vals) == len(rows) and max(vals) == z - DAY
    assert all(v and Decimal(v).is_finite() and Decimal(v) >= 0 for v in vals.values())
    assert all(a <= t < z and t % DAY == 0 for t in vals)
    gaps = sorted(set(range(min(vals), z, DAY)) - vals.keys())
    return vals, gaps


def end_patch(feed, s):
    _, z = feed.bounds[s, "5m"]
    last = feed.chunks[s, "2026-11"][0]
    left = int(last[-1, 0])
    bars, _ = d.data.api(feed.client, s, "5m", left, z)
    d.data.check(bars, left, z, o.FIVE)
    assert np.array_equal(bars[0, :5], last[-1, :5])
    raw = d.data.fetch(feed.client, FUND, {"instId": s, "after": z + 1, "limit": 25})
    assert all(v["instId"] == s and v["realizedRate"] for v in raw)
    data = sorted((int(v["fundingTime"]), float(v["realizedRate"])) for v in raw)
    previous = feed.rates[s, "2026-11"][0]
    edge = max(t for t, v in previous)
    assert edge in dict(data) and max(t for t, v in data) == z
    assert abs(dict(data)[edge] - dict(previous)[edge]) < 1e-14
    return (
        bars[1:],
        [(t, v) for t, v in data if t > edge],
        {
            "first": left + o.FIVE,
            "end": z,
            "bar_sha": hashlib.sha256(bars.astype("<f8").tobytes()).hexdigest(),
            "fee_overlap": edge,
            "source": FUND,
            "prints": [[t, v] for t, v in data if t >= edge],
        },
    )


def archived(path, name):
    manifest = json.loads((path / "summary.json").read_text())
    return b.r.ctx.p.archive(path / name, manifest["files"][name])


def existing():
    """Recover previously paid legs and actual funding, keyed by identical half-year."""
    books, groups = h.old(h.config())
    rates = m.rule.funding()
    rates["prior"] = h.data.source()["funding"]
    original = archived(m.ROOT, "okx26-clock-accounts.json.gz")
    results = {}
    for i, n in enumerate(books):
        left = books[n], groups[n], rates[n], original["accounts"][n]["m15_edge_reject"]
        if n == "primary":
            results[n] = (left, None)
            continue
        which = ("first", "second")[i % 2]
        root = b.ROOT if i < 2 else b.x.ROOT

        def read(name, source=root):
            return archived(source, "okx34-" + name + ".json.gz")

        meta = read("inputs")["periods"][which]
        feed = read("signals")[which]
        book = read(which + "-orders")["book"]
        vals = read("earlier-accounts" if i < 2 else "accounts")["accounts"]
        right = right_group(meta, feed, book, vals[which]["m15_edge_reject"])
        assert left[0]["window"] == right[0]["window"]
        results[n] = (left, right)
    return results


def right_group(meta, feed, book, account):
    ready, _ = b.x.precision(m.rule.parent.upper.quote.lb.executable)(feed)
    rows = m.rule.parent.sample("prior", ready["batches"], -1)
    assert {r["event"] for r in rows} == {
        t["event"] for t in book["tickets"] if not t["draw"]
    }
    return book, (rows, book["tickets"]), meta["funding"], account


def fetch_slices(records, client):
    """Load exactly each retained native holding interval, including both matched draws."""
    from types import SimpleNamespace

    from . import m1_five_fifteen as direct

    bounds = set()
    for pair in records.values():
        for item in pair:
            if item is None:
                continue
            _, (rows, tickets), _, _ = item
            keep = {r["event"] for r in rows if b.r.accepts(r)}
            bounds.update(m.rule.window(t) for t in tickets if t["event"] in keep)
    proxy = SimpleNamespace(
        base=SimpleNamespace(History=lambda: client),
        okx_intraday=direct.audit.okx_intraday,
    )
    load = b.r.scoped(direct.load, audit=proxy)
    cache = load(
        [
            (None, {"symbol": s, "origin": a, "t": z}, None, None)
            for s, a, z in sorted(bounds)
        ]
    )
    assert set(cache) == bounds
    assert all(direct.valid(cache[k][1], k[1], k[2]) for k in bounds)
    return cache


def benchmark(feed):
    def load(k):
        a, z = feed.bounds[("APE-USDT-SWAP", k)]
        assert {v for (s, kind), v in feed.bounds.items() if k == kind} == {(a, z)}
        arr, src = d.data.api(feed.client, d.REFERENCE, k, a, z)
        d.data.check(arr, a, z, d.data.STEPS[k])
        return (d.REFERENCE, k), (arr, src)

    with ThreadPoolExecutor(2) as pool:
        return dict(pool.map(load, d.data.STEPS))


def extension(desk):
    cfg = config()
    q = d.periods(
        desk, dict(d.config(), dates_utc_exclusive=cfg["dates_utc_exclusive"][-3:])
    )["second"]
    feed = d.Feed({"second": q})
    feed.months = [k for k in feed.months if k[1] != "2026-12"]
    feed.fees = [k for k in feed.fees if k[1] != "2026-12"]
    return feed


def extend_one(feed, tails, s):
    # The November archive ends at 16:00 UTC. The official API supplies the rest.
    splice, payments, checks = tails[s]
    key = (s, "2026-11")
    series, url, digest, stamps = feed.chunks[key]
    end = feed.bounds[s, "5m"][1]
    if series[-1, 0] + o.FIVE != end:
        assert series[-1, 0] + o.FIVE == splice[0, 0] == checks["first"]
        feed.chunks[key] = (np.vstack([series, splice]), url, digest, stamps)
    assert feed.chunks[key][0][-1, 0] + o.FIVE == end
    old, url, digest = feed.rates[key]
    assert max(t for t, v in old) in (checks["fee_overlap"], end)
    if max(t for t, v in old) < end:
        feed.rates[key] = (old + payments, url, digest)
    assert max(t for t, v in feed.rates[key][0]) == end


def verify(feed, ref, tails):
    def check(s):
        extend_one(feed, tails, s)

        def read(key, period):
            assert key == s and period == "15m"
            return ref[s]

        x, info = b.r.scoped(d.finish_five, read_file=read)(feed, s)
        assert not info["residual_m15_diffs"], (s, info["residual_m15_diffs"][:3])
        info["tail"] = tails[s][2]
        info["ref_digest"] = hashlib.sha256(
            ref[s][0][:, :5].astype("<f8").tobytes()
        ).hexdigest()
        return x, info

    if not hasattr(feed, "verified"):
        feed.verified = {}
    return fill_map(feed.verified, feed.qs["second"]["symbols"], check, 5)


def ready(feed, reference, recovery):
    """Pin every bar used by the single new calendar, including BTC context."""
    assert not feed.failures and set(feed.chunks) == set(feed.months)
    assert set(feed.hourly) == set(feed.hours)
    fees = d.funding(feed)
    q = feed.qs["second"]
    assert set(q["symbols"]) == set(feed.verified) == set(q["spans"])
    market = {}
    for _, s, k, a, z in h.limits(feed.qs):
        if k == "5m":
            arr = feed.verified[s][0]
            src = "OKX monthly and native M5 through latest UTC boundary"
        else:
            arr, src = feed.hourly[s, k]
        d.data.check(arr, a, z, d.data.STEPS[k])
        market[s, k] = (arr, src)
        info = q.setdefault("bars", {}).setdefault(s, {})
        info[k] = {
            "source": src,
            "sha256": hashlib.sha256(arr.astype("<f8").tobytes()).hexdigest(),
            "n": len(arr),
            "left": a,
        }
        if k == "5m":
            px = arr[arr[:, 0] >= q["spans"][s]["left"] - 289 * o.FIVE, :5]
            info["ohlc_sha256"] = hashlib.sha256(px.astype("<f8").tobytes()).hexdigest()
    assert set(reference) == {(d.REFERENCE, k) for k in d.data.STEPS}
    assert d.REFERENCE not in q["symbols"]
    benchmark = {
        k: hashlib.sha256(arr.astype("<f8").tobytes()).hexdigest()
        for (_, k), (arr, _) in reference.items()
    }
    market = b.r.normalized(market)
    market.update(reference)
    details = {
        "period": q,
        "benchmark": benchmark,
        "checks": {s: feed.verified[s][1] for s in q["symbols"]},
        "recovery": recovery,
        "fee_files": dict(sorted(fees.items())),
        "price_files": dict(sorted((w[1], w[2]) for w in feed.chunks.values())),
    }
    return market, details
