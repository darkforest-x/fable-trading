"""Restore all out-of-roster OKX quotes in memory, never alter the candle store.

Original public H1 and H4 data warm up the desk. For every M5 series check
archived minutes against the existing native M15 prices before use.
"""

from __future__ import annotations

import hashlib
import io
import json
import subprocess
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from . import m1d_clock_check as m
from .m1a_replay import audit

h, r, o = m.h, m.replay, m.o
data = h.data
ROOT = m.ROOT.parent / "exp-spike-m1d-transfer-okx34-20261223-v1"


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    assert o.sha(m.ROOT / "summary.json") == cfg["parent_hash"]
    assert cfg["source"] == o.sha(Path(m.__file__))
    assert cfg["arms"] == [
        "base",
        json.loads((m.ROOT / "selection.json").read_text())["selected"],
    ]
    names = sorted(
        x.name.split("_")[1] + "-USDT-SWAP" for x in o.ROOT.glob(cfg["roster_path"])
    )
    assert names == cfg["roster"] and len(set(names)) == 54
    old = m.prior("inputs")["periods"]["first"]["symbols"]
    assert sorted(set(names) - set(old)) == cfg["symbols"] and len(cfg["symbols"]) == 34
    return cfg


def native_path(sym, period):
    base = o.ROOT / "data" / ("kline_deep" if period == "15m" else "kline_fetched")
    (path,) = base.glob(f"okx_{sym.replace('-', '_')}_{period}_*.csv")
    return path


def periods(desk, cfg):
    prior = m.prior("inputs")["periods"]["first"]
    first = {}
    for s in cfg["symbols"]:
        with native_path(s, "15m").open() as f:
            next(f)
            left = int(next(f).split(",")[0])
        # A conservative lower bound for coverage, never infer earlier history.
        first[s] = {k: left // width * width for k, width in data.STEPS.items()}
    template = dict(
        prior,
        symbols=cfg["symbols"],
        first=first,
        windows={"prior": [o.millis(cfg["dates_utc_exclusive"][-1])]},
    )
    return r.scoped(h.frames, data=SimpleNamespace(source=lambda: template))(desk, cfg)


def bounds(qs):
    result = {}
    for _, s, k, a, b in h.limits(qs):
        x, y = result.get((s, k), (a, b))
        result[s, k] = min(a, x), max(b, y)
    return result


def bin_bars(x, n):
    """Collapse consecutive closed bars. Caller validates alignment and continuity."""
    z = x.reshape(-1, n, 6)
    return np.column_stack(
        [
            z[:, 0, 0],
            z[:, 0, 1],
            z[:, :, 2].max(1),
            z[:, :, 3].min(1),
            z[:, -1, 4],
            z[:, :, 5].sum(1).round(6),
        ]
    )


def traded_bars(x, n):
    """A zero-volume prefix carries the previous close, never an opening trade."""
    z = x.reshape(-1, n, 6)
    active = z[:, :, 5] > 0
    out = bin_bars(x, n)
    first = active.argmax(axis=1)
    traded = active.any(axis=1)
    out[traded, 1] = z[np.arange(len(z)), first, 1][traded]
    for col, fill, fn in ((2, -np.inf, np.max), (3, np.inf, np.min)):
        out[traded, col] = fn(np.where(active, z[:, :, col], fill), axis=1)[traded]
    return out


def zip_five(client, s, month):
    url = f"{data.MONTH}/{month.replace('-', '')}/{s}-candlesticks-{month}.zip?v=999"
    blob = data.fetch(client, url)
    with zipfile.ZipFile(io.BytesIO(blob)) as f:
        member = s + "-candlesticks-" + month + ".csv"
        raw = f.read(member)
        lines = raw.splitlines()
        assert all(
            line.startswith(s.encode() + b",") and line.endswith(b",1")
            for line in lines[1:]
        )
        a = np.loadtxt(
            io.BytesIO(raw), delimiter=",", skiprows=1, usecols=[8, 1, 2, 3, 4, 5]
        )
    x = data.unique_minutes(a)
    left = int(x[0, 0])
    end = int(x[-1, 0]) + 60000
    assert left % o.FIVE == end % o.FIVE == 0
    data.check(x, left, end, 60000)
    direct = bin_bars(x, 5)
    actual = traded_bars(x, 5)
    disputed = actual[(actual != direct).any(axis=1), 0].astype(np.int64)
    return actual, url, hashlib.sha256(blob).hexdigest(), disputed


def read_file(s, k):
    p = native_path(s, k)
    x = np.loadtxt(p, delimiter=",", skiprows=1, usecols=range(6))
    assert (np.diff(x[:, 0]) > 0).all()
    return x, str(p.relative_to(o.ROOT))


def hourly(client, s, k, a, b):
    if k == "1H":
        x, source = read_file(s, k)
        i, j = x[:, 0].searchsorted([a, b])
        if (
            j > i
            and x[j - 1, 0] == b - data.STEPS[k]
            and (np.diff(x[i:j, 0]) == data.STEPS[k]).all()
        ):
            if x[i, 0] == a:
                return x[i:j], source
            pre, _ = data.api(client, s, k, a, int(x[i, 0]))
            return np.vstack([pre, x[i:j]]), source + " + native API prefix"
    return data.api(client, s, k, a, b)


def one_rate(task):
    s, month = task
    with tempfile.TemporaryDirectory() as d:
        _, url, sha, rows, _ = h.funding.fetch((Path(d), s, month))
    return rows, url, sha


class Feed:
    """Only successful requests are reused during retries. Never drop a symbol."""

    def __init__(self, qs):
        self.qs = qs
        self.bounds = bounds(qs)
        self.client = audit.base.History()
        self.archive = audit.base.History()
        self.hourly = {}
        self.chunks = {}
        self.rates = {}
        self.checked = {}
        self.failures = {}
        self.hours = [k for k in self.bounds if k[1] != "5m"]
        self.months = [
            (s, t)
            for (s, k), (a, b) in self.bounds.items()
            if k == "5m"
            for t in h.funding.months(a, b)
        ]
        self.fees = sorted(
            {
                (s, t)
                for q in qs.values()
                for s, v in q["spans"].items()
                for t in h.funding.months(v["left"], v["end"])
            }
        )

    def collect(self, kind):
        todo, dest = {
            "hours": (self.hours, self.hourly),
            "months": (self.months, self.chunks),
            "fees": (self.fees, self.rates),
        }[kind]

        def work(key):
            if key in dest:
                return
            try:
                if kind == "hours":
                    a, b = self.bounds[key]
                    x, src = hourly(self.client, *key, a, b)
                    data.check(x, a, b, data.STEPS[key[1]])
                    value = x, src
                elif kind == "months":
                    value = zip_five(self.archive, *key)
                else:
                    value = one_rate(key)
                dest[key] = value
                self.failures.pop((kind, key), None)
            except (
                AssertionError,
                OSError,
                subprocess.CalledProcessError,
                KeyError,
                RuntimeError,
                ValueError,
                zipfile.BadZipFile,
            ) as exc:
                self.failures[kind, key] = str(exc)[:200] or type(exc).__name__

        with ThreadPoolExecutor(5) as pool:
            list(pool.map(work, todo))
        return len(dest), len(todo)


def funding(feed):
    """Keep actual OKX archive timestamps. Check hourly alignment and all joins."""
    rates = {}
    assert set(feed.rates) == set(feed.fees)
    for (s, _), (rows, _, _) in sorted(feed.rates.items()):
        for stamp, value in rows:
            h.funding.f.merge(rates.setdefault(s, {}), stamp, value)
    last = {}
    for q in feed.qs.values():
        q["funding"] = {}
        for s, span in q["spans"].items():
            official = h.funding.checked(rates[s], span["left"], span["end"])
            assert all(t % 3600000 == 0 for t, _ in official)
            if s in last:
                assert last[s] == official[0]
            last[s] = official[-1]
            q["funding"][s] = {"ticks": official, "prints": official}
    return {url: digest for _, url, digest in feed.rates.values()}


def native_checks(a, b, stamps):
    """Cover every disputed bar and both boundary pages with nonoverlapping reads."""
    horizon = 300 * o.FIVE
    stop = a
    for t in sorted({a, max(a, b - horizon), *map(int, stamps)}):
        if t >= b:
            break
        if t >= stop:
            stop = min(b, t + horizon)
            yield t, stop


def quarters(five, ref):
    """Compare native M15 to M5 over fully present UTC quarters only."""
    a, b = int(five[0, 0]), int(five[-1, 0]) + o.FIVE
    a = (a + o.QUARTER - 1) // o.QUARTER * o.QUARTER
    b = b // o.QUARTER * o.QUARTER
    i, j = five[:, 0].searchsorted([a, b])
    l, u = ref[:, 0].searchsorted([a, b])
    data.check(ref[l:u], a, b, o.QUARTER)
    agg = traded_bars(five[i:j], 3)
    diffs = (agg[:, :5] != ref[l:u, :5]).any(axis=1)
    return len(agg), agg[diffs, 0].astype(np.int64)


def finish_five(feed, s):
    a, b = feed.bounds[s, "5m"]
    archives = [feed.chunks[k] for k in feed.months if k[0] == s]
    rows = np.vstack([v[0] for v in archives])
    changed = np.concatenate([v[3] for v in archives])
    x = rows[(rows[:, 0] >= a) & (rows[:, 0] < b)].copy()
    data.check(x, a, b, o.FIVE)
    direct, source = read_file(s, "15m")
    count, mismatch = quarters(x, direct)
    disputed = {int(t) for t in changed if a <= t < b}
    for stamp in mismatch:
        disputed.update(int(stamp) + i * o.FIVE for i in range(3))
    pages = list(native_checks(a, b, disputed))
    replaced = []
    checked = 0
    different_volume = 0
    for start, end in pages:
        key = (s, start, end)
        if key not in feed.checked:
            result, _ = data.api(feed.client, s, "5m", start, end)
            data.check(result, start, end, o.FIVE)
            feed.checked[key] = result
        actual = feed.checked[key]
        left, right = x[:, 0].searchsorted([start, end])
        orig = x[left:right]
        diff = (orig[:, :5] != actual[:, :5]).any(axis=1)
        replaced.extend(actual[diff, 0].astype(int).tolist())
        different_volume += int((np.abs(orig[:, 5] - actual[:, 5]) > 1e-6).sum())
        orig[:] = actual
        checked += len(actual)
    data.check(x, a, b, o.FIVE)
    _, residual = quarters(x, direct)
    assert set(residual) <= set(mismatch), (s, len(residual))
    return x, {
        "native_15m": source,
        "quarters": count,
        "disputed_5m": len(disputed),
        "native_pages": pages,
        "native_bars": checked,
        "volume_changes": different_volume,
        "price_changes": replaced,
        "initial_m15_diffs": mismatch.tolist(),
        "residual_m15_diffs": residual.tolist(),
    }


def verify_fives(feed):
    if not hasattr(feed, "verified"):
        feed.verified = {}
    missing = [s for s, k in feed.bounds if k == "5m" and s not in feed.verified]

    def job(s):
        feed.verified[s] = finish_five(feed, s)

    with ThreadPoolExecutor(5) as pool:
        list(pool.map(job, missing))
    return len(feed.verified)


def build(feed):
    assert set(feed.chunks) == set(feed.months)
    assert set(feed.hourly) == set(feed.hours)
    fees = funding(feed)
    verify_fives(feed)
    checks = {s: feed.verified[s][1] for s in sorted(feed.verified)}
    cache = {}
    for key in h.limits(feed.qs):
        _, s, k, a, b = key
        if k == "5m":
            x = feed.verified[s][0]
            src = "OKX confirmed minute archives and verified five-minute pages"
        else:
            x, src = feed.hourly[s, k]
        i, j = x[:, 0].searchsorted([a, b])
        cache[key] = x[i:j], src
    markets = h.provenance(feed.qs, cache)
    details = {
        "periods": feed.qs,
        "checks": checks,
        "fee_files": dict(sorted(fees.items())),
        "price_files": dict(sorted((v[1], v[2]) for v in feed.chunks.values())),
    }
    return markets, details


REFERENCE = "BTC-USDT-SWAP"


def benchmark(feed):
    """The original Swift chart always reads BTC, even when it is not tradable."""

    def get(k):
        a = min(
            start for (_, period), (start, end) in feed.bounds.items() if period == k
        )
        b = max(end for (_, period), (start, end) in feed.bounds.items() if period == k)
        if k != "5m":
            z, src = hourly(feed.client, REFERENCE, k, a, b)
        else:
            split = o.millis("2026-02-01")
            prev, old = data.local(REFERENCE, k, a, split)
            following, new = data.local(REFERENCE, k, split - data.DAY, b)
            assert np.array_equal(prev[-288:, :5], following[:288, :5])
            z, src = np.vstack([prev, following[288:]]), old + " + " + new
        data.check(z, a, b, data.STEPS[k])
        return (REFERENCE, k), (z, src)

    with ThreadPoolExecutor(3) as pool:
        return dict(pool.map(get, data.STEPS))
