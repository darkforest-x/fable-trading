"""Native V4.2 mode comparison, lower side only. All outcomes are price labels.

Run .venv/bin/python -m yoyo.research_workspace.playbook_recovery.mode_comparison
--products <pinned-Debug> --out <unused-directory>. Clock times are UTC seconds.
"""
import argparse
import gzip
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
from . import lower_breaks as lb
from .replay import DAY, STORE, UNIVERSE

PREVIOUS = lb.PAIRS.parents[1] / "exp-playbook-v42-lower-break-okx26-20261218-v1/okx26-lower-breaks.json"
MODES = ("single", "both")
WINDOW = 24
FIELDS = ("mid_touch", "high_touch", "mid_close", "above_high")
CUTOFF = {"1H": inv.END, "1D": inv.END // DAY * DAY}
STEPS = {"1H": 3600, "1D": DAY}


def daily(symbol):
    """Read exchange days ending at UTC midnight, never reconstruct them from 1H."""
    path = STORE / f"{symbol}-USDT-SWAP.sqlite3"
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
        rows = db.execute("SELECT t,o,h,l,c,v FROM candles WHERE period='1D' AND t>=? AND t<? ORDER BY t",
                          ((inv.BASE // DAY) * DAY * 1000, CUTOFF["1D"] * 1000)).fetchall()
    a = np.asarray(rows, dtype="<f8")
    a[:, 0] /= 1000
    t, o, h, l, c, v = a.T
    if not (t[0] % DAY == 0 and np.array_equal(t, np.arange(t[0], CUTOFF["1D"], DAY))
            and np.isfinite(a).all() and ((l > 0) & (l <= np.minimum(o, c))
            & (h >= np.maximum(o, c)) & (v >= 0)).all()):
        raise ValueError(f"Incomplete or invalid 1D data for {symbol}")
    return a


def strata(a, step):
    """Use only closed returns: hourly 24/720 RV and rank, daily 7/56."""
    if step == 3600:
        return inv.keys_at_close(a)
    t = pd.to_datetime(a[:, 0] + step, unit="s", utc=True)
    rv = np.log(pd.Series(a[:, 4])).diff().pow(2).rolling(7).sum().pow(.5)
    bucket = np.floor(3 * rv.rolling(56).rank(pct=True)).clip(upper=2).fillna(-1)
    return np.stack([4 * t.year + t.quarter, t.dayofweek >= 5, bucket.astype(int)], axis=1)


def controls(a, keys, step, j, left, right):
    """Uniform eligible clocks, equal weight within each event. Future returns never select controls."""
    width = 169 if step == 3600 else 92
    k = np.arange(max(0, j-width), min(len(a), j+width+1))
    times = a[k, 0] + step
    assert keys[j, 2] >= 0
    return k[(keys[k] == keys[j]).all(axis=1) & (np.abs(k-j) > WINDOW)
             & (times >= left) & (times + WINDOW * step <= right)]


def first(mask):
    indices = np.flatnonzero(mask)
    return int(indices[0]) if indices.size else None


def bottom(a, j, edge):
    """The known break low is excluded. Include the first reclaim bar's low, then stop."""
    bars = a[j+1:j+1+WINDOW]
    if len(bars) != WINDOW:
        raise ValueError("Incomplete window")
    i = first(bars[:, 4] >= edge)
    return float(bars[:None if i is None else i+1, 3].min())


def return_delay(a, j, low):
    """A sweep at the bar low can precede its own close. Never assume an order for the high."""
    return first(a[j:j+1+WINDOW, 4] >= low)


def targets(a, j, mid, high):
    """At reclaim only its close is known in order. The following 24 bars count in full."""
    bars = a[j+1:j+1+WINDOW]
    if len(bars) != WINDOW:
        raise ValueError("Incomplete window")
    peak = max(a[j, 4], bars[:, 2].max())
    close = max(a[j, 4], bars[:, 4].max())
    return np.array([peak >= mid, peak >= high, close >= mid, close > high], dtype=int)


def study_slices(period):
    step = STEPS[period]
    return [(name, left // step * step, right // step * step) for name, left, right in inv.SLICES]


class Study:
    def __init__(self, a, period):
        self.a = a
        self.step = STEPS[period]
        self.start = int(a[0, 0]) + 65 * DAY
        self.cutoff = min(CUTOFF[period], int(a[-1, 0]) + self.step)
        self.keys = strata(a, self.step)
        self.slices = study_slices(period)

    def index(self, t):
        return int((t - self.a[0, 0]) / self.step) - 1

    def label(self, j, ready, function):
        """Use the same information time and scaled barriers on matched random paths."""
        a = self.a
        t = int(a[j, 0]) + self.step
        name, left, right = next((s for s in self.slices if s[1] <= t < s[2]), self.slices[-1])
        r = dict(t=t, period=name, cluster=int(self.keys[j, 0]), close=float(a[j, 4]))
        if t + WINDOW * self.step > self.cutoff:
            return dict(r, skip="incomplete")
        if ready < left or t + WINDOW * self.step > right:
            return dict(r, skip="split")
        idx = controls(a, self.keys, self.step, j, max(self.start, left), min(right, self.cutoff))
        obs = np.atleast_1d(function(j, 1.0)).tolist()
        null = [function(k, a[k, 4] / a[j, 4]) for k in idx]
        return dict(r, obs=obs, n=len(idx), random=np.atleast_1d(np.mean(null, axis=0)).tolist() if null else None)

    def geometry(self, j, ready, edge, lines):
        """Both projections use exactly one path when the two modes share a break clock."""
        def error(k, scale):
            return 10000 * np.abs(lines * scale - bottom(self.a, k, edge * scale)) / self.a[k, 4]

        r = self.label(j, ready, error)
        if "obs" in r:
            r["bottom"] = bottom(self.a, j, edge)
        return r

    def inspect(self, boxes):
        a = self.a
        kept = []
        for i, b in enumerate(boxes):
            if b["ready"] < self.start:
                continue
            until = boxes[i+1]["ready"] if i+1 < len(boxes) else self.cutoff
            b = dict(b, next_ready=until if i+1 < len(boxes) else None)
            kept.append(b)
            lo, line, ready = b["low"], b["line"], b["ready"]
            start = self.index(ready) + 1
            assert start >= 0 and a[start-1, 0] + self.step == ready
            if line <= 0:
                b["skip"] = "nonpositive"
                continue
            if b["end"]:
                j = self.index(b["end"])
                closes = a[j-1:j+1, 4]
                if np.all(closes < lo):
                    r = self.geometry(j, ready, lo, np.array([line]))
                    r["prior"] = bool(a[start:j+1, 3].min() <= line)
                    b["break"] = r
                else:
                    assert np.all(closes > b["high"])
            # The chart keeps projecting an expired box until its successor becomes observable.
            hit = first(a[start:self.index(until)+1, 3] < line)
            if hit is None:
                continue
            j = start + hit
            r = self.label(j, ready, lambda k, s: int(return_delay(a, k, lo*s) is not None))
            b["sweep"] = r
            delay = return_delay(a, j, lo)
            if delay is None:
                continue
            k = j + delay
            r["reclaim"] = int(a[k, 0]) + self.step
            b["recovery"] = self.label(k, ready, lambda p, s: targets(a, p, b["mid"]*s, b["high"]*s))
        return kept

    def paired_breaks(self, modes):
        tables = [{b["end"]: b for b in modes[m] if "break" in b} for m in MODES]
        output = []
        for t in sorted(tables[0].keys() & tables[1].keys()):
            x, y = (table[t] for table in tables)
            edge = min(x["low"], y["low"])
            lines = np.array([x["line"], y["line"]])
            item = self.geometry(self.index(t), min(x["ready"], y["ready"]), edge, lines)
            item.update(lines=lines.tolist(), fresh=not (x["break"]["prior"] or y["break"]["prior"]))
            output.append(item)
        return output

def summarize(rows):
    """Mean per event. Cluster uncertainty for event-minus-clock contrasts across symbols."""
    good = [r for r in rows if "obs" in r]
    matched = [r for r in good if r["n"]]
    s = dict(total=len(rows), complete=len(good), matched=len(matched),
             clocks=sum(r["n"] for r in matched))
    if good:
        s["all"] = np.mean([r["obs"] for r in good], axis=0).tolist()
        s["median"] = np.median([r["obs"] for r in good], axis=0).tolist()
    if not matched:
        return s
    obs = np.array([r["obs"] for r in matched])
    null = np.array([r["random"] for r in matched])
    clusters, ids = np.unique([r["cluster"] for r in matched], return_inverse=True)
    effect = obs - null
    s.update(actual=obs.mean(axis=0).tolist(), random=null.mean(axis=0).tolist(),
             excess=effect.mean(axis=0).tolist(), clusters=len(clusters))
    if len(clusters) > 1:
        rng = np.random.default_rng(20261218)
        draws = rng.integers(len(clusters), size=(5000, len(clusters)))
        n = np.bincount(ids)[draws].sum(axis=1)
        means = [np.bincount(ids, weights=col)[draws].sum(axis=1) / n for col in effect.T]
        s["interval"] = np.percentile(means, [2.5, 97.5], axis=1).T.tolist()
    return s


def unique_clocks(boxes, field):
    complete = [b for b in boxes if field in b and "obs" in b[field]]
    counts = Counter(b[field]["t"] for b in complete)
    return {b[field]["t"]: b for b in complete if counts[b[field]["t"]] == 1}


def pairs(groups, field):
    """Within-symbol intersections only. Positive contrast favors both for either endpoint."""
    paired = []
    for group in groups.values():
        if field == "break":
            for r in group["pairs"]:
                if "obs" not in r or r["lines"][0] == r["lines"][1]:
                    continue
                paired.append(dict(r, obs=[r["obs"][0]-r["obs"][1]],
                                   random=[r["random"][0]-r["random"][1]] if r["n"] else None))
        else:
            tables = [unique_clocks(group[m], field) for m in MODES]
            # If multiple boxes reclaim together, there is no unique pair. Do not choose by outcome.
            for t in sorted(tables[0].keys() & tables[1].keys()):
                a, b = [table[t] for table in tables]
                if (a["mid"], a["high"]) == (b["mid"], b["high"]):
                    continue
                x, y = a[field], b[field]
                assert x["n"] == y["n"]
                paired.append(dict(x, obs=np.subtract(y["obs"], x["obs"]).tolist(),
                                   random=np.subtract(y["random"], x["random"]).tolist() if x["n"] else None))
    return paired


def summary(groups):
    results = {}
    for m in MODES:
        boxes = [b for g in groups.values() for b in g[m]]
        results[m] = dict(boxes=len(boxes))
        for field in ("break", "sweep", "recovery"):
            results[m][field] = summarize([b[field] for b in boxes if field in b])
    same = [r for g in groups.values() for r in g["pairs"] if "obs" in r]
    distinct = pairs(groups, "break")
    results.update(common_breaks=summarize(same), changed_lines=summarize(distinct),
                   fresh_changed=summarize([r for r in distinct if r["fresh"]]),
                   changed_targets=summarize(pairs(groups, "recovery")))
    return results


def run(products):
    digest = hashlib.sha256(PREVIOUS.read_bytes()).hexdigest()
    assert digest == "eff9aed47b1c4aca5280a2f29a3e6e9fbb7fdf5b5857ad6b28e30dcb82a88f87"
    archive = json.loads(PREVIOUS.read_text())
    mac = products.resolve() / "SPIKE.app/Contents/MacOS"
    lib = mac / "SPIKE.debug.dylib"
    assert hashlib.sha256(lib.read_bytes()).hexdigest() == archive["library_sha256"]
    assert hashlib.sha256(inv.CONFIRMATION.read_bytes()).hexdigest() == archive["selector_sha256"]
    result = dict(created=datetime.now(timezone.utc).isoformat(), versions=[platform.python_version(),
                  np.__version__, pd.__version__], library_sha256=archive["library_sha256"],
                  selector_sha256=archive["selector_sha256"], previous_sha256=digest, cutoff=CUTOFF,
                  window=WINDOW, fields=FIELDS, modes=MODES, units="UTC seconds, USDT, absolute errors in bps",
                  periods={})
    with tempfile.TemporaryDirectory() as d:
        exe = Path(d) / "ranges"
        source = Path(__file__).with_name("mode_ranges.swift")
        subprocess.run(["xcrun", "swiftc", "-O", "-I", products, "-Xlinker", "-rpath", "-Xlinker",
                        mac, lib, source, "-o", exe], check=True)
        for period in ("1D", "1H"):
            def build(sym):
                a = daily(sym) if period == "1D" else lb.hourly(sym)
                sha = hashlib.sha256(a.tobytes()).hexdigest()
                raw = subprocess.check_output([exe, period], input=json.dumps(a.tolist()).encode())
                study = Study(a, period)
                modes = {m: study.inspect(v) for m, v in json.loads(raw).items()}
                if period == "1H":
                    old = archive["symbols"][sym]
                    assert old["data_sha256"] == sha and old["counts"]["confirmed"] == len(modes["single"])
                    prev = {r["t"]: r for r in old["events"]}
                    new = {b["end"]: b for b in modes["single"] if "break" in b}
                    assert new.keys() == prev.keys()
                    for t, b in new.items():
                        assert (b["ready"], b["high"], b["low"]) == (prev[t]["ready"], prev[t]["hi"], prev[t]["low"])
                        if "obs" in prev[t]:
                            assert abs(b["break"]["obs"][0] - prev[t]["obs"][1]) < 1e-8
                return dict(start=study.start, count=len(a), data_sha256=sha, pairs=study.paired_breaks(modes), **modes)

            with ThreadPoolExecutor(max_workers=3) as pool:
                groups = dict(zip(UNIVERSE, pool.map(build, UNIVERSE)))
            result["periods"][period] = dict(slices=study_slices(period), symbols=groups, summary=summary(groups))
            print(f"{period}: {len(groups)} symbols verified", flush=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--products", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    out = args.out / "okx26-modes.json.gz"
    if out.exists():
        raise FileExistsError(out)
    data = run(args.products)
    with out.open("xb") as stream:
        stream.write(gzip.compress(json.dumps(data, allow_nan=False, separators=(",", ":")).encode(), mtime=0))
