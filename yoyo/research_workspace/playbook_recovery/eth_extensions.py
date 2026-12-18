"""First chart-visible ETH hourly V4.2 extension contacts. No fills or model filters.

Run .venv/bin/python -m yoyo.research_workspace.playbook_recovery.eth_extensions
--products <SPIKE Debug products> --out <unused directory>. Timestamps are UTC seconds.
"""
import argparse
import hashlib
import json
import platform
import sqlite3
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from .replay import DAY, STORE, aggregate, clock

START, RECENT, END = 1608296400, 1789736400, 1797598800
BASE = START - 65 * DAY
METRICS = ("edge", "inside", "mid")


def data():
    path = STORE / "ETH-USDT-SWAP.sqlite3"
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
        db.execute("BEGIN")

        def fetch(period, step):
            values = db.execute("SELECT t,o,h,l,c,v FROM candles WHERE period=? AND t>=? AND t<? ORDER BY t",
                                (period, BASE * 1000, END * 1000))
            a = np.array(values.fetchall(), dtype=float)
            a[:, 0] /= 1000
            t, o, h, l, c, v = a.T
            assert np.array_equal(t, np.arange(BASE, END, step)) and np.isfinite(a).all()
            assert ((l > 0) & (l <= np.minimum(o, c)) & (h >= np.maximum(o, c)) & (v >= 0)).all()
            return a
        return fetch("5m", 300), fetch("1H", 3600)


def native(h, products):
    mac = products.resolve() / "SPIKE.app/Contents/MacOS"
    lib = mac / "SPIKE.debug.dylib"
    with tempfile.TemporaryDirectory() as d:
        bridge = Path(d) / "ranges"
        subprocess.run(["xcrun", "swiftc", "-O", "-I", products, "-Xlinker", "-rpath", "-Xlinker",
                        mac, lib, Path(__file__).with_name("eth_ranges.swift"), "-o", bridge], check=True)
        out = subprocess.check_output([bridge], input=json.dumps(h.tolist()).encode())
    return [json.loads(line) for line in out.splitlines()], hashlib.sha256(lib.read_bytes()).hexdigest()


def contacts(m, boxes):
    """Use the chart lifetime [ready, next ready), even after signal invalidation."""
    for i, b in enumerate(boxes):
        until = boxes[i + 1]["ready"] if i + 1 < len(boxes) else m[-1, 0] + 300
        left, right = np.searchsorted(m[:, 0], [b["ready"], until])
        for side in ("lower", "upper"):
            x = m[left:right]
            hit = np.flatnonzero(x[:, 3] <= b[side] if side == "lower" else x[:, 2] >= b[side])
            if len(hit):
                yield int(left + hit[0]), b, side, int(until)


def outcome(m, h, j, box, side, scale=1.0):
    """Start at the 5m contact close. Do not credit the contact wick as a return."""
    t = int(m[j, 0]) + 300
    until = min(t + DAY, int(m[-1, 0]) + 300)
    path = m[j + 1:j + 289]
    a, b = np.searchsorted(h[:, 0], [t - 3600, until - 3599])
    hours = h[a:b]
    up = side == "lower"
    low, high = box["low"] * scale, box["high"] * scale
    line = box[side] * scale
    prices = np.r_[m[j, 4], path[:, 2 if up else 3]]
    times = np.r_[t, path[:, 0]]

    def first(x, hit):
        ix = np.flatnonzero(hit)
        return int(x[ix[0]]) if ix.size else None

    edge = first(times, prices >= low if up else prices <= high)
    mid = first(times, prices >= box["mid"] * scale if up else prices <= box["mid"] * scale)
    inside = first(hours[:, 0] + 3600, (hours[:, 4] >= low) & (hours[:, 4] <= high))
    # Include the entire 5m return candle in the excursion bound, without intrabar ordering.
    end = (edge - t) // 300 + 1 if edge is not None else len(path)
    if (up and prices[0] >= low) or (not up and prices[0] <= high):
        end = 0
    adverse = m[j:j + 1 + end, 3 if up else 2]
    peak = int(adverse.argmin() if up else adverse.argmax())
    return dict(edge=edge, inside=inside, mid=mid, until=until, extreme=float(adverse[peak]),
                extreme_bar=int(m[j + peak, 0]), overshoot_pct=float(100 * (adverse[peak] / line - 1)
                                                                      * (-1 if up else 1)),
                last=float(m[j + len(path), 4]))


def clocks(m):
    """For each 5m close use the last completed 15m trailing RV rank and NY clock."""
    vol = clock(aggregate(m, 3))[:, 2]
    j = (np.arange(len(m)) + 1) // 3 - 1
    ny = pd.to_datetime(m[:, 0] + 300, unit="s", utc=True).tz_convert("America/New_York")
    weeks = ny.tz_localize(None).normalize() - pd.to_timedelta(ny.dayofweek, unit="d")
    return np.stack([weeks.asi8, ny.hour // 6, ny.minute, np.where(j >= 0, vol[j], -1)], axis=1)


def matches(m, keys, j):
    """Exact uniform random-time expectation for non-overlapping 24h paths."""
    idx = np.arange(max(0, j - 169 * 12), min(len(m), j + 169 * 12 + 1))
    t = m[idx, 0] + 300
    assert keys[j, 3] >= 0
    return idx[(keys[idx] == keys[j]).all(axis=1) & (m[idx, 0] >= START) &
               (t + DAY <= END) & (np.abs(idx - j) > 288)]


def study(m, h, boxes):
    keys = clocks(m)
    rows = []
    for j, box, side, until in contacts(m, boxes):
        touch = int(m[j, 0])
        if touch < START:
            continue
        row = outcome(m, h, j, box, side)
        complete = touch + 300 + DAY <= END
        row.update(ready=box["ready"], touch=touch, contact_close=float(m[j, 4]), side=side,
                   replaced=until if until < END else None, complete=complete,
                   expired=bool(box["invalidated"] and box["invalidated"] <= touch),
                   stratum="recent" if touch >= RECENT else "earlier")
        if complete:
            others = [outcome(m, h, k, box, side, m[k, 4] / m[j, 4]) for k in matches(m, keys, j)]
            row["n"] = len(others)
            if others:
                row["random"] = {name: sum(x[name] is not None for x in others) / len(others)
                                 for name in METRICS}
        rows.append(row)
    return sorted(rows, key=lambda r: r["touch"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--products", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    out = args.out / "eth1h-first-touches.json"
    if out.exists():
        raise FileExistsError(out)
    m, h = data()
    boxes, sha = native(h, args.products)
    assert boxes[-1]["high"] == 1422.55 and boxes[-1]["low"] == 1350.01
    rows = study(m, h, boxes)
    drift = h[(aggregate(m, 12)[:, 1:5] != h[:, 1:5]).any(axis=1), 0].astype(int).tolist()
    result = dict(start=START, recent=RECENT, end=END, warmup=BASE, n1h=len(h), n5=len(m),
                  mismatched_hours=drift, library_sha256=sha, mode="singleSide, useLastTest",
                  time_units="UTC seconds, touch/edge/mid = 5m bar opens or contact close, inside = 1H end",
                  versions=[platform.python_version(), np.__version__, pd.__version__],
                  created=pd.Timestamp.now(tz="UTC").isoformat(), boxes=boxes, events=rows)
    args.out.mkdir(parents=True, exist_ok=True)
    with out.open("x") as f:
        json.dump(result, f, allow_nan=False, separators=(",", ":"))
        f.write("\n")


if __name__ == "__main__":
    main()
