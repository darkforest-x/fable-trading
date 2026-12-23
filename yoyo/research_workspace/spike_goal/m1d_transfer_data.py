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
    return bin_bars(x, 5), url, hashlib.sha256(blob).hexdigest()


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
