"""Native V4.2 lower excursions after break confirmation, without trade simulation.

Run .venv/bin/python -m yoyo.research_workspace.playbook_recovery.lower_breaks
--products <pinned-Debug> --out <new-directory>. Anchor pairs and the OKX universe
come from inverse_ranges and replay. The bridge adds only the native expiry time.
"""
import argparse
import hashlib
import json
import platform
import sqlite3
import subprocess
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from . import inverse_ranges as inv
from .replay import DAY, STORE, UNIVERSE

PAIRS = inv.REFERENCE.parents[1] / "exp-playbook-v42-inverse-btceth-20261218-v1/btceth-anchor-pairs.json"
PRIMARY = ("BTC", "ETH")
FIELDS = ("seed_error", "wick_error", "seed_sweep", "wick_sweep", "seed_return", "wick_return",
          "wick_mid", "wick_high")


def hourly(symbol):
    """Use complete native 1H rows only and discard the first 65 days of each history."""
    path = STORE / f"{symbol}-USDT-SWAP.sqlite3"
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
        rows = db.execute("SELECT t,o,h,l,c,v FROM candles WHERE period='1H' AND t>=? AND t<? ORDER BY t",
                          (inv.BASE * 1000, inv.END * 1000)).fetchall()
    h = np.asarray(rows, dtype="<f8")
    h[:, 0] /= 1000
    t, o, high, low, close, v = h.T
    if not (t[0] % 3600 == 0 and np.array_equal(t, np.arange(t[0], inv.END, 3600))
            and np.isfinite(h).all() and ((low > 0) & (low <= np.minimum(o, close))
            & (high >= np.maximum(o, close)) & (v >= 0)).all()):
        raise ValueError(f"Invalid or incomplete hourly history for {symbol}")
    return h


def bridge(products, scratch, original):
    source, selector_sha = inv.traced_source()
    mac = products.resolve() / "SPIKE.app/Contents/MacOS"
    lib = mac / "SPIKE.debug.dylib"
    if selector_sha != original["selector_sha256"] or hashlib.sha256(lib.read_bytes()).hexdigest() != original["library_sha256"]:
        raise ValueError("The original BTC/ETH native engine is required")
    anchor = '"ready": range.readyTime,'
    assert source.count(anchor) == 1
    main = scratch / "main.swift"
    main.write_text(source.replace(anchor, anchor + ' "expiry": range.invalidatedAt ?? 0,'))
    exe = scratch / "ranges"
    subprocess.run(["xcrun", "swiftc", "-O", "-I", products, "-Xlinker", "-rpath", "-Xlinker",
                    mac, lib, main, "-o", exe], check=True)
    return exe


def break_context(h, b):
    """Use only known bars from ready through the native expiry close, including its low."""
    if not b["expiry"]:
        return None
    start = int((b["ready"] - h[0, 0]) / 3600)
    j = int((b["expiry"] - h[0, 0]) / 3600) - 1
    assert 0 <= start < j < len(h) and h[j, 0] + 3600 == b["expiry"]
    close = h[j - 1:j + 1, 4]
    if np.all(close > b["hi"]):
        return None
    assert np.all(close < b["lo"]) and h[j - 2, 4] >= b["lo"]
    lo = b["lo"]
    # Keep the chart low fixed even for the low-revision context group.
    seed = float(inv.projections(lo, b["seed_hi"])[0])
    wick = float(inv.projections(lo, b["hi"])[0])
    assert wick <= seed and (b["hi"] == b["seed_hi"] or lo == b["seed_lo"])
    known_low = float(h[start:j + 1, 3].min())
    prior = "both" if known_low <= wick else "seed_only" if known_low <= seed else "neither"
    return j, seed, wick, known_low, prior


def path_label(future, close, levels):
    """Label bars strictly after the break. A low precedes the same bar's closing print.

    The first excursion stops at the first close back above or on the low. A later
    leg cannot count as a sweep. Continuation closes keep the original 24h deadline.
    """
    if len(future) != 24:
        raise ValueError("Need a complete 24h horizon")
    seed, wick, low, high = levels
    c = future[:, 4]
    back = np.flatnonzero(c >= low)
    first = int(back[0]) if back.size else None
    part = future if first is None else future[:first + 1]
    arg = int(part[:, 3].argmin())
    bottom = float(part[arg, 3])
    ss, ws = bottom < seed, bottom < wick
    reclaimed = first is not None
    values = [abs(bottom - seed) * 10000 / close, abs(bottom - wick) * 10000 / close,
              ss, ws, ss and reclaimed, ws and reclaimed,
              ws and np.any(c >= (high + low) / 2), ws and np.any(c > high)]
    return np.array(values, dtype=float), bottom, arg, first


def clocks(h, keys, j, levels, left, right):
    """Uniform matched clock average. Preserve every level as a ratio of the observed close."""
    idx = inv.controls(h, keys, j, left, right)
    if not len(idx):
        return 0, None
    results = [path_label(h[k + 1:k + 25], h[k, 4], levels * (h[k, 4] / h[j, 4]))[0] for k in idx]
    return len(idx), np.mean(results, axis=0).tolist()


def events(h, boxes):
    start = int(h[0, 0]) + 65 * DAY
    keys = inv.keys_at_close(h)
    counts = Counter()
    output = []
    for i, b in enumerate(boxes):
        if b["ready"] < start:
            continue
        counts["confirmed"] += 1
        ctx = break_context(h, b)
        if ctx is None:
            counts["upper" if b["expiry"] else "still_open"] += 1
            continue
        j, seed, wick, known, prior = ctx
        t = int(b["expiry"])
        group, left, right = next(s for s in inv.SLICES if s[1] <= t < s[2])
        close = float(h[j, 4])
        row = dict(ready=b["ready"], t=t, period=group, close=close, low=b["lo"],
                   seed_hi=b["seed_hi"], hi=b["hi"], prior_low=known, prior=prior,
                   changed=b["hi"] > b["seed_hi"], seed_line=seed, wick_line=wick)
        output.append(row)
        counts["lower"] += 1
        if t + DAY > right or b["ready"] < left or wick <= 0:
            row["skip"] = ("nonpositive" if wick <= 0 else "incomplete" if t + DAY > inv.END else "split")
            continue
        assert keys[j, 2] >= 0
        levels = np.array([seed, wick, b["lo"], b["hi"]])
        obs, bottom, arg, back = path_label(h[j + 1:j + 25], close, levels)
        n, random = clocks(h, keys, j, levels, max(start, left), right)
        row.update(obs=obs.tolist(), bottom=bottom, bottom_bar=t + arg * 3600,
                   reclaim=None if back is None else t + (back + 1) * 3600,
                   replaced=i + 1 < len(boxes) and boxes[i + 1]["ready"] < t + DAY,
                   n=n, random=random, ny_week=int(keys[j, 0]))
    return dict(start=start, n1h=len(h), data_sha256=hashlib.sha256(h.tobytes()).hexdigest(),
                counts=dict(counts), events=output)


def summarize(rows):
    """Group paired differences by NY week, with related symbols in the same cluster."""
    matched = [r for r in rows if r["n"]]
    result = dict(total=len(rows), matched=len(matched), clocks=sum(r["n"] for r in matched),
                  wick_closer=sum(r["obs"][1] < r["obs"][0] for r in rows),
                  seed_closer=sum(r["obs"][0] < r["obs"][1] for r in rows))
    if rows:
        result["all"] = np.mean([r["obs"] for r in rows], axis=0).tolist()
    if not matched:
        return result
    obs = np.array([r["obs"] for r in matched])
    null = np.array([r["random"] for r in matched])
    result.update(actual=obs.mean(axis=0).tolist(), random=null.mean(axis=0).tolist())
    gains = (obs[:, 0] - obs[:, 1]) - (null[:, 0] - null[:, 1])
    weeks, ids = np.unique([r["ny_week"] for r in matched], return_inverse=True)
    result.update(weeks=len(weeks), excess_wick_gain=float(gains.mean()))
    if len(weeks) > 1:
        # Bootstrap calendar clusters, not individual symbols or matched clocks.
        rng = np.random.default_rng(20261218)
        draws = rng.integers(len(weeks), size=(5000, len(weeks)))
        sample = np.bincount(ids, weights=gains)[draws].sum(axis=1) / np.bincount(ids)[draws].sum(axis=1)
        result["week_interval"] = np.percentile(sample, [2.5, 97.5]).tolist()
    return result


def summaries(groups):
    result = {}
    for pool in ("BTC_ETH", "other24"):
        rows = [r for sym, data in groups.items() if (sym in PRIMARY) == (pool == "BTC_ETH")
                for r in data["events"] if "obs" in r]
        changed = [r for r in rows if r["changed"]]
        cohorts = {"revised": changed, "fresh_native": [r for r in rows if r["prior"] != "both"]}
        for prior in ("neither", "seed_only", "both"):
            cohorts[prior] = [r for r in changed if r["prior"] == prior]
        for period, _, _ in inv.SLICES:
            cohorts[period] = [r for r in changed if r["period"] == period]
        result[pool] = {k: summarize(v) for k, v in cohorts.items()}
    return result


def run(products):
    sha = hashlib.sha256(PAIRS.read_bytes()).hexdigest()
    assert sha == "8cabf6dbc0f8802fc460b8d6781704bddf4b7b46a8816167953da46944e22399"
    archive = json.loads(PAIRS.read_text())
    with tempfile.TemporaryDirectory() as d:
        exe = bridge(products, Path(d), archive)

        def build(symbol):
            h = hourly(symbol)
            raw = subprocess.check_output([exe], input=json.dumps(h.tolist()).encode())
            boxes = [json.loads(line) for line in raw.splitlines()]
            if symbol in PRIMARY:
                expected = archive["symbols"][symbol]
                assert hashlib.sha256(h.tobytes()).hexdigest() == expected["data_sha256"]
                actual = [b for b in boxes if b["ready"] >= inv.START]
                assert len(actual) == len(expected["events"])
                for b, old in zip(actual, expected["events"]):
                    assert all(v == old[k] for k, v in b.items() if k != "expiry")
            data = events(h, boxes)
            print(symbol, data["counts"], flush=True)
            return data

        symbols = list(PRIMARY) + [s for s in UNIVERSE if s not in PRIMARY]
        with ThreadPoolExecutor(max_workers=3) as pool:
            groups = dict(zip(symbols, pool.map(build, symbols)))
    return dict(created=datetime.now(timezone.utc).isoformat(), slices=inv.SLICES, fields=FIELDS,
                units="UTC seconds, USDT, absolute errors in bps of break close. First low timestamp is hour open.",
                method="Frozen first lower excursion after two 1H closes, through first reclaim close or 24h.",
                versions=[platform.python_version(), np.__version__, pd.__version__], pairs_sha256=sha,
                library_sha256=archive["library_sha256"], selector_sha256=archive["selector_sha256"],
                summary=summaries(groups), symbols=groups)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--products", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    target = args.out / "okx26-lower-breaks.json"
    if target.exists():
        raise FileExistsError(target)
    data = run(args.products)
    with target.open("x") as stream:
        stream.write(json.dumps(data, allow_nan=False, separators=(",", ":")) + "\n")
