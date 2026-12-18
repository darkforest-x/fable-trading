"""Compare two ex-ante V4.2 geometries with ex-post extrema, without a touch filter.

Run .venv/bin/python -m yoyo.research_workspace.playbook_recovery.inverse_ranges
--products <SpikeDesktop Debug products> --out <new directory>. Native OKX 1H only.
The forward high and low are labels, never inputs to anchor selection. No orders.
"""
import argparse
import hashlib
import json
import platform
import sqlite3
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from .eth_extensions import BASE, END, RECENT, START
from .replay import DAY, SPLIT, STORE

REFERENCE = (Path(__file__).resolve().parents[3] / "experiments/active"
             / "exp-playbook-v42-1618-eth1h-20261218-v1/eth1h-first-touches.json")
CONFIRMATION = (Path(__file__).resolve().parents[2] / "discipline_app/native/SpikeDesktop"
                / "SpikeDesktop/Core/StructureRangeConfirmation.swift")
SLICES = (("early", START, SPLIT), ("later", SPLIT, RECENT), ("review", RECENT, END))


def traced_source():
    """Add a seed observer to the pinned native source in memory. Never modify app files."""
    source = CONFIRMATION.read_text()
    sha = hashlib.sha256(source.encode()).hexdigest()
    if sha != "ddcf94254600865721dbc76820e2b563f784fb69454b72e6491b1f93c4221ec3":
        raise ValueError("Unexpected V4.2 selector source")
    selector = source[:source.index("    static func compute(")] + source[source.index("    static func confirmed("):]
    selector = selector.replace("func confirmed(", "func traced(_ origins: inout [StructureRange], ")
    selector = selector.replace("result.append(box)", "origins.append(pending[j].seed)\n                        result.append(box)")
    return Path(__file__).with_suffix(".swift").read_text() + "\n" + selector, sha


def projections(lo, hi):
    span = hi - lo
    return np.array([lo - .618 * span, hi + .618 * span])


def inverse(bottom, top):
    """Ex-post implied box for two extremes, with no constraint that either anchor existed."""
    center = (bottom + top) / 2
    half = (top - bottom) / (2 * 2.236)
    return [center - half, center + half]


def read_hourly(symbol):
    path = STORE / f"{symbol}-USDT-SWAP.sqlite3"
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
        rows = db.execute("SELECT t,o,h,l,c,v FROM candles WHERE period='1H' AND t>=? AND t<? ORDER BY t",
                          (BASE * 1000, END * 1000)).fetchall()
    h = np.asarray(rows, dtype="<f8")
    h[:, 0] /= 1000
    t, o, high, low, c, v = h.T
    if not (np.array_equal(t, np.arange(BASE, END, 3600)) and np.isfinite(h).all()
            and ((low > 0) & (low <= np.minimum(o, c)) & (high >= np.maximum(o, c)) & (v >= 0)).all()):
        raise ValueError(f"{symbol} incomplete or invalid 1H series")
    return h


def keys_at_close(h):
    """Use 24 closed hourly log returns and the trailing 30-day rank at each clock."""
    rv = np.log(pd.Series(h[:, 4])).diff().pow(2).rolling(24).sum().pow(.5)
    vol = np.floor(3 * rv.rolling(720).rank(pct=True)).clip(upper=2).fillna(-1)
    ny = pd.to_datetime(h[:, 0] + 3600, unit="s", utc=True).tz_convert("America/New_York")
    week = ny.tz_localize(None).normalize() - pd.to_timedelta(ny.dayofweek, unit="d")
    return np.stack([week.asi8, ny.hour // 6, vol.astype(int)], axis=1)


def controls(h, keys, j, start, end):
    """Return all matched close indices with a complete, disjoint next day in this slice."""
    idx = np.arange(max(0, j - 169), min(len(h), j + 170))
    times = h[idx, 0] + 3600
    return idx[(keys[idx] == keys[j]).all(axis=1) & (np.abs(idx - j) >= 24)
               & (times >= start) & (times + DAY <= end)]


def label(h, j, relative):
    """Compare both projected lines with extremes on bars j+1 through j+24 inclusive."""
    future = h[j + 1:j + 25]
    if len(future) != 24:
        raise ValueError("Incomplete label")
    extremes = np.array([future[:, 3].min(), future[:, 2].max()])
    errors = np.abs(relative - extremes / h[j, 4]).mean(axis=1) * 10000
    return extremes.tolist(), errors.tolist()


def evaluate(h, boxes):
    keys = keys_at_close(h)
    events = []
    for b in boxes:
        t = int(b["ready"])
        if t < START:
            continue
        name, left, right = next(x for x in SLICES if x[1] <= t < x[2])
        j = (t - BASE) // 3600 - 1
        assert h[j, 0] + 3600 == t and b["seed_ready"] < t and keys[j, 2] >= 0
        assert max(b["lo_time"], b["hi_time"]) < b["retest"] and b["retest"] + 10800 == t
        assert b["lo"] <= b["seed_lo"] < b["seed_hi"] <= b["hi"]
        seed, wick = projections(b["seed_lo"], b["seed_hi"]), projections(b["lo"], b["hi"])
        row = dict(b, period=name, changed=not np.array_equal(seed, wick), close=float(h[j, 4]))
        events.append(row)
        if t + DAY > right:
            row["skip"] = "incomplete" if right == END else "split"
            continue
        relative = np.stack([seed, wick]) / h[j, 4]
        bounds, errors = label(h, j, relative)
        idx = controls(h, keys, j, left, right)
        row.update(bounds=bounds, implied=inverse(*bounds), error=errors, n=len(idx))
        if len(idx):
            row["random"] = np.mean([label(h, k, relative)[1] for k in idx], axis=0).tolist()
    return events


def summarize(rows):
    """Positive differences mean the confirmed outer wick has smaller price error."""
    valid = [r for r in rows if "error" in r]
    changed = [r for r in valid if r["changed"]]
    paired = [r for r in changed if r["n"]]

    def mean(group, key="error"):
        return np.mean([r[key] for r in group], axis=0).tolist() if group else None

    delta = [r["error"][0] - r["error"][1] for r in changed]
    return dict(total=len(rows), complete=len(valid), all_error=mean(valid), changed=len(changed),
                wick_closer=sum(d > 1e-8 for d in delta), seed_closer=sum(d < -1e-8 for d in delta),
                changed_error=mean(changed), matched=len(paired), paired_error=mean(paired),
                random_error=mean(paired, "random"), clocks=sum(r["n"] for r in paired),
                adjacent_overlaps=sum(b["ready"] - a["ready"] < DAY for a, b in zip(changed, changed[1:])))


def study(products):
    reference = json.loads(REFERENCE.read_text())
    mac = products.resolve() / "SPIKE.app/Contents/MacOS"
    library = mac / "SPIKE.debug.dylib"
    sha = hashlib.sha256(library.read_bytes()).hexdigest()
    if sha != reference["library_sha256"]:
        raise ValueError("Use the native build recorded for the original ETH study")
    result = dict(created=datetime.now(timezone.utc).isoformat(), start=START, end=END,
                  warmup=BASE, slices=SLICES, library_sha256=sha, versions=[
                      platform.python_version(), np.__version__, pd.__version__,
                      subprocess.check_output(["xcrun", "swiftc", "--version"], text=True).strip()],
                  price_units="USDT. Error arrays [seed, wick] in bps. Times UTC epoch seconds.",
                  mode="1H singleSide useLastTest. All boxes, next 24 closed hours, disjoint matched clocks.",
                  symbols={})
    with tempfile.TemporaryDirectory() as d:
        bridge = Path(d) / "inverse"
        source, result["selector_sha256"] = traced_source()
        main_file = Path(d) / "main.swift"
        main_file.write_text(source)
        subprocess.run(["xcrun", "swiftc", "-O", "-I", products, "-Xlinker", "-rpath", "-Xlinker",
                        mac, library, main_file, "-o", bridge], check=True)
        for symbol in ("ETH", "BTC"):
            h = read_hourly(symbol)
            raw = subprocess.check_output([bridge], input=json.dumps(h.tolist()).encode())
            boxes = [json.loads(line) for line in raw.splitlines()]
            if symbol == "ETH":
                assert [(b["ready"], b["lo"], b["hi"]) for b in boxes] == [
                    (b["ready"], b["low"], b["high"]) for b in reference["boxes"]]
            rows = evaluate(h, boxes)
            summary = {name: summarize([r for r in rows if r["period"] == name]) for name, _, _ in SLICES}
            summary["all"] = summarize(rows)
            result["symbols"][symbol] = dict(n1h=len(h), data_sha256=hashlib.sha256(h.tobytes()).hexdigest(),
                                              summary=summary, events=rows)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--products", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    out = args.out / "btceth-anchor-pairs.json"
    if out.exists():
        raise FileExistsError(out)
    data = study(args.products)
    with out.open("x") as f:
        f.write(json.dumps(data, allow_nan=False, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main()
