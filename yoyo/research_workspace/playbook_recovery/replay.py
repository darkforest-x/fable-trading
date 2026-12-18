"""Native SpikeDesktop V4 recovery and same-pivot V3 event study, local OKX perpetuals.

Run with .venv/bin/python -m yoyo.research_workspace.playbook_recovery.replay
--products <DerivedData/Build/Products/Debug> --out <new-output-directory>.
No trades. Prices start at the first observable close, labels start on the next bar.
"""
import argparse
import concurrent.futures
import hashlib
import json
import platform
import sqlite3
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

DAY = 86400
START, SPLIT, REVIEW, END = 1608278400, 1751328000, 1789718400, 1797580800
STORE = Path.home() / "Library/Application Support/Fable/ImpulseMonitor/full-history"
UNIVERSE = ("AAVE ADA AVAX BNB BTC DOGE ENA ETH HYPE INJ LINK LTC MOODENG NIGHT PEPE "
            "PIPPIN SOL SUI TRUMP TRX UNI VVV WIF XRP YB ZEC").split()
BRIDGE = Path(__file__).with_name("main.swift")


def bars(db, period, step, base):
    """Read complete, strictly aligned OHLCV, without repairing gaps."""
    rows = db.execute("SELECT t,o,h,l,c,v FROM candles WHERE period=? AND t>=? AND t<? ORDER BY t",
                      (period, base * 1000, END * 1000))
    data = np.empty(((END - base) // step, 6), dtype="<f8")
    i = 0
    while True:
        chunk = rows.fetchmany(16384)
        if not chunk:
            break
        data[i:i + len(chunk)] = chunk
        i += len(chunk)
    data[:, 0] /= 1000
    if i != len(data) or not np.array_equal(data[:, 0], np.arange(base, END, step)):
        raise ValueError(f"Incomplete {period} grid")
    _, o, h, l, c, v = data.T
    if not (np.isfinite(data).all() and ((l > 0) & (v >= 0) & (l <= np.minimum(o, c))
                                        & (h >= np.maximum(o, c))).all()):
        raise ValueError(f"Invalid {period} OHLCV")
    return data


def aggregate(m, n):
    a = m.reshape(-1, n, 6)
    return np.column_stack((a[:, 0, 0], a[:, 0, 1], a[:, :, 2].max(1), a[:, :, 3].min(1),
                            a[:, -1, 4], a[:, :, 5].sum(1)))


def load(sym):
    path = STORE / f"{sym}-USDT-SWAP.sqlite3"
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
        db.execute("BEGIN")
        first = max(db.execute("SELECT min(t) FROM candles WHERE period=?", (p,)).fetchone()[0]
                    for p in ("5m", "1H"))
        base = max(START - 65 * DAY, ((first + 86399999) // 86400000) * DAY)
        m, h = bars(db, "5m", 300, base), bars(db, "1H", 3600, base)
    # The original study always used native 1H. Record any real price discrepancies.
    mismatch = (aggregate(m, 12)[:, 1:5] != h[:, 1:5]).any(axis=1)
    return m, aggregate(m, 3), h, base + 65 * DAY, h[mismatch, 0].astype(int).tolist()


def clock(q):
    """At closed 15m bar i use 96 past log returns and their trailing 30-day RV rank."""
    c = pd.Series(q[:, 4])
    rv = np.log(c).diff().pow(2).rolling(96).sum().pow(.5)
    vol = np.floor(3 * rv.rolling(30 * 96).rank(pct=True)).clip(upper=2).fillna(-1)
    ny = pd.to_datetime(q[:, 0] + 900, unit="s", utc=True).tz_convert("America/New_York")
    week = (ny.tz_localize(None).normalize() - pd.to_timedelta(ny.dayofweek, unit="d"))
    return np.stack([week.asi8, ny.hour // 6, vol.astype(int)], axis=1)


def passage(path, mid, extreme):
    """Return first-touch labels and times, explicitly keeping dual hits unresolved."""
    up = np.flatnonzero(path[:, 2] >= mid)
    down = np.flatnonzero(path[:, 3] <= extreme)
    a, b = (int(x[0]) if x.size else len(path) for x in (up, down))
    first = "mid" if a < b else "sweep" if b < a else "same_bar" if a < len(path) else "neither"
    return dict(first=first, mid_time=int(path[a, 0]) if a < len(path) else None,
                sweep_time=int(path[b, 0]) if b < len(path) else None)


def matched(m, q, keys, start, event, t, until):
    """Uniform random close expectation, excluding overlap with the whole event window."""
    base = int(m[0, 0])
    j = (t - base) // 900 - 1
    n = (until - t) // 300
    if n <= 0 or until > int(m[-1, 0]) + 300:
        return None
    c = q[j, 4]
    mid, low = event["mid"], event["extreme"]
    assert low < c < mid and keys[j, 2] >= 0
    path = m[(j + 1) * 3:(j + 1) * 3 + n]
    obs = passage(path, mid, low)
    obs.update(move=float(100 * (path[-1, 4] / c - 1)), price=float(c))
    # A DST transition can extend an NY calendar week to 169 hours.
    idx = np.arange(max(0, j - 676), min(len(q), j + 677))
    times = q[idx, 0] + 900
    use = ((keys[idx] == keys[j]).all(axis=1) & (times > start) &
           (times + n * 300 <= m[-1, 0] + 300) &
           ((times >= until) | (times + n * 300 <= event["t4"])))
    results = []
    for k in idx[use]:
        p = m[(k + 1) * 3:(k + 1) * 3 + n]
        scale = q[k, 4] / c
        first = passage(p, mid * scale, low * scale)["first"]
        results.append([100 * (p[-1, 4] / q[k, 4] - 1), first == "mid",
                        first == "sweep", first == "same_bar"])
    obs["controls"] = len(results)
    if results:
        obs.update(zip(("random_move", "random_mid", "random_sweep", "random_same_bar"),
                       np.mean(results, axis=0).tolist()))
    return obs


def wait_labels(wait, row):
    """Only post-V4 closes through the V3 confirmation close can establish a hold."""
    assert len(wait) >= 3 and len(wait) % 3 == 0
    q = aggregate(wait, 3)
    lost = q[:, 4] < row["low"]
    before = passage(wait, row["mid"], row["extreme"])
    return dict(wait_bars=len(q), lost_closes=int(lost.sum()), wick_bars=int((q[:, 3] < row["low"]).sum()),
                first_loss=int(q[lost, 0][0] + 900) if lost.any() else None, wait_first=before["first"])


def label(sym, row, m, q, keys, start):
    base = int(m[0, 0])
    row["symbol"] = sym
    row["sample"] = ("review" if sym in ("BTC", "ETH") and row["first"] > REVIEW else
                     "early" if row["first"] < SPLIT else "late")
    if "t4" not in row:
        return
    t4, t3 = row["t4"], row.get("t3")
    a = (row["origin"] - base) // 300
    pivot = a + int(m[a:a + 3, 3].argmin())
    assert m[pivot, 3] == row["extreme"]
    row["pivot"] = int(m[pivot, 0])
    row["mid"] = (row["low"] + row["high"]) / 2
    row["state"] = ("earlier" if t3 and t3 < t4 else "same" if t3 == t4 else "later" if t3 else
                    "open" if row["eligibility"] == "pierced" and row["week_end"] > END else "absent")
    row["from4"] = matched(m, q, keys, start, row, t4, t4 + DAY)
    if row["state"] != "later":
        return
    row.update(wait_labels(m[(t4 - base) // 300:(t3 - base) // 300], row))
    if row["wait_first"] == "neither":
        row["remaining"] = matched(m, q, keys, start, row, t3, t4 + DAY)
        row["from3"] = matched(m, q, keys, start, row, t3, t3 + DAY)


def replay(sym, binary):
    m, q, h, start, drift = load(sym)
    native = subprocess.run([binary, sym, str(start)], check=True, stdout=subprocess.PIPE,
                            input=q.tobytes() + h.tobytes())
    rows = [json.loads(line) for line in native.stdout.splitlines()]
    audit = rows.pop()
    audit.update(start=start, n5=len(m), n1h=len(h), mismatched_hours=drift)
    keys = clock(q)
    for row in rows:
        label(sym, row, m, q, keys, start)
    print(sym, len(rows), sum("t4" in r for r in rows), sum(r.get("state") == "later" for r in rows),
          "hourly differences", len(drift), flush=True)
    return audit, rows


def verify_review(rows):
    seen = [r for r in rows if r["sample"] == "review"]
    assert len(seen) == 13 and sum("msb4_time" in r for r in seen) == 2
    example, = [r for r in seen if "t4" in r]
    assert example["symbol"] == "ETH" and example["extreme"] == 1302.47
    for col, hour in [("pivot", "00:25"), ("t4", "04:15"), ("t3", "08:45")]:
        assert example[col] == int(pd.Timestamp("2026-12-17 " + hour, tz="Asia/Shanghai").timestamp())
    assert (example["wait_bars"], example["lost_closes"], example["wick_bars"]) == (18, 0, 6)
    assert [example[key]["controls"] for key in ("from4", "remaining", "from3")] == [14, 32, 24]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--products", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    out = args.out / "okx26-events.json"
    if out.exists():
        raise FileExistsError(out)
    mac = args.products.resolve() / "SPIKE.app/Contents/MacOS"
    lib = mac / "SPIKE.debug.dylib"
    with tempfile.TemporaryDirectory() as temp:
        binary = Path(temp) / "native"
        subprocess.run(["xcrun", "swiftc", "-O", "-I", args.products, "-Xlinker", "-rpath", "-Xlinker",
                        mac, lib, BRIDGE, "-o", binary], check=True)
        with concurrent.futures.ProcessPoolExecutor(max_workers=args.workers) as pool:
            tasks = {s: pool.submit(replay, s, binary) for s in UNIVERSE}
            records = {s: t.result() for s, t in tasks.items()}
    rows = [row for _, group in records.values() for row in group]
    verify_review(rows)
    assert len({(r["symbol"], r["ready"]) for r in rows}) == len(rows)
    obj = dict(start=START, split=SPLIT, review=REVIEW, cutoff=END, ts_unit="UTC seconds",
               native_sha256=hashlib.sha256(lib.read_bytes()).hexdigest(),
               environment=[platform.python_version(), pd.__version__, np.__version__,
                            subprocess.check_output(["xcrun", "swiftc", "--version"], text=True).strip()],
               generated=pd.Timestamp.now(tz="UTC").isoformat(),
               coverage={s: audit for s, (audit, _) in records.items()}, events=rows)
    args.out.mkdir(parents=True, exist_ok=True)
    with out.open("x") as f:
        json.dump(obj, f, allow_nan=False, separators=(",", ":"))
        f.write("\n")


if __name__ == "__main__":
    main()
