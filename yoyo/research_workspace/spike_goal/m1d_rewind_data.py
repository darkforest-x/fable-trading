"""Rehydrate the registered 2024 OKX input in memory, without writing a candle store.

Historical OKX public monthly files or
history-candles supply the exact pre-hashed prefixes, never substitute exposures.
"""

from __future__ import annotations

import hashlib
import io
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import numpy as np

from . import mac_backward_native as native
from . import observe as o
from . import peers as p

STEPS = {"5m": o.FIVE, "1H": o.FIVE * 12, "4H": o.FIVE * 48}
DAY = 288 * o.FIVE
MONTH = "https://static.okx.com/cdn/okex/traderecords/candlesticks/monthly"
ENDPOINT = "https://www.okx.com/api/v5/market/history-candles"


def source():
    return p.archive(native.SOURCE, native.SHA)


def bounds(span, info, period):
    if period == "5m":
        return info["bounds"]["5m"], span["end"]
    step = STEPS[period]
    a = span["first_week"] - (50 if period == "4H" else 16) * DAY
    return (a + step - 1) // step * step, span["end"] // step * step


def check(x, lft, end, step):
    assert np.array_equal(x[:, 0], np.arange(lft, end, step))
    assert x.shape[1] == 6 and np.isfinite(x).all()
    assert (x[:, 3] > 0).all() and (x[:, 5] >= 0).all()
    assert (x[:, 3] <= np.minimum(x[:, 1], x[:, 4])).all()
    assert (x[:, 2] >= np.maximum(x[:, 1], x[:, 4])).all()


def local(s, period, lft, end):
    for kind in (
        "kline_fetched",
        "crypto/market/kline_deep_5m",
        "kline_preholdout_okx_5m",
    ):
        for f in sorted(
            (o.ROOT / "data" / kind).glob(f"okx_{s.replace('-', '_')}_{period}_*.csv")
        ):
            x = np.loadtxt(f, delimiter=",", skiprows=1, usecols=range(6))
            a, b = x[:, 0].searchsorted([lft, end])
            if b - a == (end - lft) // STEPS[period]:
                return x[a:b].copy(), str(f.relative_to(o.ROOT))
    return None


def fetch(client, url, params=None):
    import requests

    if not hasattr(client.local, "session"):
        client.local.session = requests.Session()
    for i in range(5):
        with client.lock:
            time.sleep(max(0, client.next_call - time.monotonic()))
            client.next_call = time.monotonic() + 0.17
        try:
            r = client.local.session.get(url, params=params, timeout=18)
            r.raise_for_status()
            if params is None:
                return r.content
            j = r.json()
            if j["code"] == "0" and j["data"]:
                return j["data"]
        except (ValueError, requests.RequestException):
            pass
        time.sleep(2**i)
    raise ValueError((url, params))


def api(client, s, period, lft, end):
    cur = end
    records = []
    while cur > lft:
        chunk = fetch(
            client,
            ENDPOINT,
            {"instId": s, "bar": period, "after": int(cur), "limit": 300},
        )
        assert int(chunk[-1][0]) < cur
        records.extend(r[:6] for r in chunk if int(r[0]) >= lft and r[8] == "1")
        cur = int(chunk[-1][0])
    return np.asarray(records[::-1], dtype="<f8"), ENDPOINT


def unique_minutes(raw):
    """Collapse only identical repeated minutes. Conflicting prints require a new read."""
    duplicate = np.flatnonzero(np.diff(raw[:, 0]) == 0)
    if len(duplicate):
        assert np.array_equal(raw[duplicate], raw[duplicate + 1])
        raw = np.delete(raw, duplicate, axis=0)
    return raw


def monthly(client, s, lft, end):
    """Aggregate exact UTC five-minute groups. December covers the UTC+8 boundary."""
    hashes = {}
    pieces = []
    for month in range(5, 13):
        stamp = f"2024-{month:02}"
        a = (
            int(datetime(2024, month, 1, tzinfo=timezone.utc).timestamp() * 1000)
            - 8 * STEPS["1H"]
        )
        b = (
            int(datetime(2024, month + 1, 1, tzinfo=timezone.utc).timestamp() * 1000)
            - 8 * STEPS["1H"]
            if month < 12
            else end
        )
        if b <= lft or a >= end:
            continue
        url = f"{MONTH}/2024{month:02}/{s}-candlesticks-{stamp}.zip?v=999"
        z = fetch(client, url)
        hashes[stamp] = hashlib.sha256(z).hexdigest()
        with (
            zipfile.ZipFile(io.BytesIO(z)) as f,
            f.open(f"{s}-candlesticks-{stamp}.csv") as handle,
        ):
            arr = np.loadtxt(
                handle, delimiter=",", usecols=[8, 1, 2, 3, 4, 5], skiprows=1
            )
            pieces.append(arr[(arr[:, 0] >= lft) & (arr[:, 0] < end)])
    raw = unique_minutes(np.vstack(pieces))
    check(raw, lft, end, 60000)
    x = raw.reshape(-1, 5, 6)
    return np.column_stack(
        [
            x[:, 0, 0],
            x[:, 0, 1],
            x[:, :, 2].max(1),
            x[:, :, 3].min(1),
            x[:, -1, 4],
            x[:, :, 5].sum(1).round(6),
        ]
    ), hashes


def validate(q, s, k, x):
    span, info = q["spans"][s], q["bars"][s]
    check(x, *bounds(span, info, k), STEPS[k])
    if k == "5m":
        prices = x[x[:, 0] >= span["left"] - 289 * o.FIVE, :5].astype("<f8")
        assert hashlib.sha256(prices.tobytes()).hexdigest() == info["ohlc_sha256"], s


def load(q, cache):
    from .m1a_replay import audit

    client = audit.base.History()

    def job(key):
        s, k = key
        if key in cache:
            validate(q, s, k, cache[key][0])
            return
        lft, end = bounds(q["spans"][s], q["bars"][s], k)
        result = local(s, k, lft, end)
        if result is None and k == "5m":
            try:
                result = monthly(client, s, lft, end)
                validate(q, s, k, result[0])
            except (AssertionError, ValueError, KeyError, zipfile.BadZipFile) as exc:
                print("Retry via OKX API", s, repr(exc)[:120], flush=True)
                result = None
        if result is None:
            result = api(client, s, k, lft, end)
        validate(q, s, k, result[0])
        cache[key] = result
        print(len(cache), s, k, flush=True)

    with ThreadPoolExecutor(5) as pool:
        list(pool.map(job, [(s, k) for k in STEPS for s in q["spans"]]))
    return len(cache)
