"""Bind the original market reader to the earlier OKX34 calendar in memory."""

from __future__ import annotations

import csv
import hashlib
import io
import zipfile
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import m1d_transfer_data as d

h, o = d.h, d.o


def recover_month(feed, s, month):
    """Do not aggregate an incomplete M5. Replace the whole bucket from OKX."""
    url = f"{d.data.MONTH}/{month.replace('-', '')}/{s}-candlesticks-{month}.zip?v=999"
    raw = d.data.fetch(feed.archive, url)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        data = z.read(f"{s}-candlesticks-{month}.csv")
    assert all(
        line.startswith(s.encode() + b",") and line.endswith(b",1")
        for line in data.splitlines()[1:]
    )
    x = d.data.unique_minutes(
        np.loadtxt(
            io.BytesIO(data), delimiter=",", skiprows=1, usecols=[8, 1, 2, 3, 4, 5]
        )
    )
    a = max(int(x[0, 0]), feed.bounds[s, "5m"][0])
    b = min(int(x[-1, 0]) + 60000, feed.bounds[s, "5m"][1])
    x = x[(x[:, 0] >= a) & (x[:, 0] < b)]
    assert a % o.FIVE == b % o.FIVE == 0
    assert (np.diff(x[:, 0]) > 0).all() and (x[:, 0] % 60000 == 0).all()
    missing = np.setdiff1d(np.arange(a, b, 60000), x[:, 0])
    affected = np.unique(missing // o.FIVE * o.FIVE)
    complete = x[~np.isin(x[:, 0] // o.FIVE * o.FIVE, affected)]
    assert (np.diff(complete.reshape(-1, 5, 6)[:, :, 0], axis=1) == 60000).all()
    five = d.traded_bars(complete, 5)
    disputed = five[(five != d.bin_bars(complete, 5)).any(axis=1), 0]
    parts = [five]
    for t in affected:
        native, _ = d.data.api(feed.client, s, "5m", int(t), int(t) + o.FIVE)
        d.data.check(native, int(t), int(t) + o.FIVE, o.FIVE)
        parts.append(native)
    merged = np.vstack(parts)
    merged = merged[merged[:, 0].argsort()]
    d.data.check(merged, a, b, o.FIVE)
    info = {"missing_minutes": missing.tolist(), "native_buckets": affected.tolist()}
    return (
        merged,
        url,
        hashlib.sha256(raw).hexdigest(),
        np.union1d(disputed, affected),
    ), info


def recover_fee(feed):
    """Reject missing prints in scope. A pre-listing null may not enter the ledger."""
    s = "ZK-USDT-SWAP"
    name = s + "-fundingrates-2024-06.zip"
    url = (
        "https://static.okx.com/cdn/okex/traderecords/swaprates/monthly/202406/" + name
    )
    blob = h.funding.f.get(url)
    start = min(q["spans"][s]["left"] for q in feed.qs.values() if s in q["spans"])
    out, outside = [], []
    with zipfile.ZipFile(io.BytesIO(blob)) as z, z.open(name[:-3] + "csv") as f:
        for row in csv.DictReader(io.TextIOWrapper(f)):
            assert row["instrument_name"] == s
            t = int(row["funding_time"])
            if row["funding_rate"] == "None":
                assert t < start
                outside.append(t)
            else:
                out.append((t, float(row["funding_rate"])))
    return (out, url, hashlib.sha256(blob).hexdigest()), outside


def repair(feed):
    coverage = {}
    for kind, key in sorted(feed.failures):
        if kind == "months" and feed.failures[kind, key] == "AssertionError":
            feed.chunks[key], coverage["/".join(key)] = recover_month(feed, *key)
        elif kind == "fees" and key == ("ZK-USDT-SWAP", "2024-06"):
            feed.rates[key], coverage["excluded_before_start"] = recover_fee(feed)
        else:
            raise ValueError((kind, key, feed.failures[kind, key]))
        del feed.failures[kind, key]
    return coverage


def reference(feed):
    def fetch(k):
        a = min(l for (s, bar), (l, u) in feed.bounds.items() if bar == k)
        b = max(u for (s, bar), (l, u) in feed.bounds.items() if bar == k)
        if k == "5m":
            x, src = d.data.local(d.REFERENCE, k, a, b)
        else:
            x, src = d.hourly(feed.client, d.REFERENCE, k, a, b)
        d.data.check(x, a, b, d.data.STEPS[k])
        return (d.REFERENCE, k), (x, src)

    with ThreadPoolExecutor(3) as pool:
        return dict(pool.map(fetch, d.data.STEPS))
