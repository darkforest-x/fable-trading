"""Recover the original OKX charts at both clocks with the desktop V3 canvas.

Only compact event geometry and PNGs persist. Week-end TP and the possibly
updated wick are display observations, never inputs to the frozen P&L.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from decimal import Decimal
from pathlib import Path

import numpy as np
from PIL import Image

from . import m1a_missed as prior
from . import m1a_replay as replay
from .m1_family_context import contexts, native_context
from .m1a_check import table
from .observe import PERIODS, QUARTER, ROOT, sha

EXPERIMENT = ROOT / "experiments/active/exp-spike-m1-family-okx26-20261223-v1"
OLD = ROOT / "experiments/active/exp-spike-m1a-missed-okx26-20261223-v1"
ORIGINAL = Path.home() / "Desktop/Spike_M1A_15m_TP_gt3_macOS_20251201_20261130"
FOLDER = Path.home() / "Desktop/Spike_M1_15m_1H_macOS_20251201_20261130"
SUBSET = "三触_原320张"
CLOCKS = {"15m": "15m", "1h": "1H"}
MODELS = ("M1-A", "M1-B", "M1-C", "M1-D")
WARM = 5 * replay.DAY


def qualifies(side, reference, peak):
    """Use the unrounded magnitude on the favorable side of the entry."""
    a, b = Decimal(str(reference)), Decimal(str(peak))
    return side * (b - a) * 100 > 3 * a


def touch(side, edge, sweep, retest):
    """Monday fixes the edge. The MSB must separate sweep and rejection."""
    if side not in (-1, 1) or side * (edge - sweep) <= 0:
        raise ValueError("Not a Monday sweep")
    if side * (retest - edge) > 0:
        return "inside"
    if side * (retest - sweep) <= 0:
        return "new_extreme" if retest != sweep else "equal_extreme"
    return "held"


def original():
    digest = json.loads((OLD / "summary.json").read_text())["files"]["charts.csv"]
    if digest != sha(OLD / "charts.csv"):
        raise ValueError("Changed 15m chart receipt")
    lookup = {r["event"]: r for r in table(OLD / "charts.csv")}
    if len(lookup) != 582 or sum(bool(r["image"]) for r in lookup.values()) != 320:
        raise ValueError("Missing M1-A rows")
    return lookup


def copy_identical(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        shutil.copyfile(source, target)
    if sha(source) != sha(target):
        raise ValueError(f"Different file at {target}")


def old_subset(root):
    selected = []
    for r in original().values():
        if not r["image"]:
            continue
        if (
            not int(r["sweep_ms"])
            < int(r["confirm_ms"])
            <= int(r["retest_ms"])
            < int(r["signal_ms"])
        ):
            raise ValueError(r["event"])
        target = root / "15m" / "M1-A" / r["image"]
        copy_identical(ORIGINAL / r["image"], target)
        if (
            touch(1, float(r["mon_low"]), float(r["sweep_low"]), float(r["retest_low"]))
            == "held"
        ):
            copy_identical(target, root / SUBSET / r["image"])
            selected.append(r["image"])
    if set(selected) != {p.name for p in (root / SUBSET).glob("*.png")}:
        raise ValueError("Invalid original subset")
    return selected


def groups():
    jobs = defaultdict(list)
    for clock in CLOCKS:
        feed, _ = prior.get(clock)
        for b in feed["batches"]:
            if b["period"] not in PERIODS:
                continue
            for r in b["rows"]:
                if (
                    r["arm"] == "V3"
                    and r["model"] in MODELS
                    and r.get("skip") != "outside_period"
                ):
                    jobs[r["symbol"], b["start"] - WARM, b["expires"]].append(
                        dict(r, clock=clock)
                    )
    return jobs


def load(jobs, client):
    """Batch overlapping OKX week requests by symbol and validate each original interval."""
    by_symbol = defaultdict(list)
    for symbol, left, end in jobs:
        by_symbol[symbol].append((left, end))
    results = {}

    def read(item):
        symbol, windows = item
        local = replay.local_bars(symbol)
        found = {}

        def collect(series, intervals, name):
            missing = []
            for left, end in intervals:
                i, j = series[:, 0].searchsorted([left, end])
                block = series[i:j]
                if replay.valid(block, left, end):
                    found[symbol, left, end] = (name, block)
                else:
                    missing.append((left, end))
            return missing

        missing = collect(local, sorted(windows), "local15")
        if missing:
            remote = replay.audit.okx_intraday(
                client, symbol, missing[0][0], missing[-1][1], 15
            )
            if remote is None or collect(remote, missing, "okx15"):
                raise ValueError(f"Missing OKX history for {symbol}")
        return found

    with ThreadPoolExecutor(5) as pool:
        for data in pool.map(read, by_symbol.items()):
            results.update(data)
    return results


def packet(key, rows, bars, root):
    symbol, left, end = key
    if not replay.valid(bars, left, end):
        raise ValueError(("15m coverage", key))
    mon = bars[480:576]
    high, low = float(mon[:, 2].max()), float(mon[:, 3].min())
    jobs = []
    for r in rows:
        side = r["side"]
        i = (r["origin"] - left) // QUARTER
        width = 4 if r["clock"] == "1h" else 1
        segment = bars[i : i + width]
        sweep = float(segment[:, 3].min() if side == 1 else segment[:, 2].max())
        plan = (r["plan_time"] - left) // QUARTER
        if (
            r["mid"] != (high + low) / 2
            or r["target"] != (high if side == 1 else low)
            or sweep * (0.9985 if side == 1 else 1.0015) != r["stop"]
            or bars[plan, 4] != r["reference"]
            or r["origin"] < left + WARM + replay.DAY
        ):
            raise ValueError(("Original quote mismatch", r["event"], r["clock"]))
        path = (
            root
            / CLOCKS[r["clock"]]
            / r["model"]
            / f"{r['week']}_{symbol.split('-')[0]}_{r['origin']}.png"
        )
        old = r["clock"] == "15m" and r["model"] == "M1-A"
        jobs.append(dict(r, path="" if old else str(path), render=not old))
    return {
        "symbol": symbol,
        "week": rows[0]["week"],
        "start": (left + WARM) // 1000,
        "end": end // 1000,
        "high": high,
        "low": low,
        "bars": bars.tolist(),
        "rows": jobs,
    }


def annotate(p, bars, r, a, source, lookup, root):
    """Check the chart geometry independently of the original simulated orders."""
    if "error" in a:
        raise ValueError((r["clock"], r["event"], a["error"]))
    side = r["side"]
    low, high = p["low"], p["high"]
    edge = low if side == 1 else high
    minute = int(bars[0, 0])

    def wick(t):
        idx = (t - minute) // QUARTER
        if not (0 <= idx < len(bars) and bars[idx, 0] == t):
            raise ValueError(t)
        return float(bars[idx, 3 if side == 1 else 2])

    mon = bars[480:576]
    edge_ms = int(mon[np.argmin(mon[:, 3]) if side == 1 else np.argmax(mon[:, 2]), 0])
    if not (
        a["clock"] == r["clock"]
        and a["event"] == r["event"]
        and edge_ms < r["origin"] == a["sweep_ms"] < r["msb"] == a["confirm_ms"]
        and a["sweep_price"] * (0.9985 if side == 1 else 1.0015) == r["stop"]
        and r["msb"] <= a["first_retest_ms"] <= r["plan_time"] < r["t"]
        and r["msb"] <= a["retest_ms"] < a["signal_ms"]
        and a["first_retest_price"] == wick(a["first_retest_ms"])
        and a["retest_price"] == wick(a["retest_ms"])
    ):
        raise ValueError(("Touch/clock mismatch", r["event"], a))
    a.update(
        mon_high=high,
        mon_low=low,
        edge_ms=edge_ms,
        source=source,
        first_touch=touch(side, edge, a["sweep_price"], a["first_retest_price"]),
        chart_touch=touch(side, edge, a["sweep_price"], a["retest_price"]),
        chart_reclaimed=side * (a["signal_price"] - edge) > 0,
        first_reclaimed=side * (r["reference"] - edge) > 0,
        updated=a["signal_ms"] != r["plan_time"] + QUARTER,
        review_d=False,
        image="",
    )
    if r["model"] == "M1-D":
        upto = (r["origin"] - minute) // QUARTER
        above = bars[579:upto:4, 4] > high
        longest = int(np.diff(np.r_[-1, np.flatnonzero(~above), len(above)]).max() - 1)
        a["outside_hours"] = longest
        a["review_d"] = (
            longest >= 2
            and (Decimal(str(a["sweep_price"])) - Decimal(str(low))) * 1000
            <= (Decimal(str(high)) - Decimal(str(low))) * 1618
        )
    if a.get("first_score") != r["score"]:
        raise ValueError(
            ("initial score mismatch", r["event"], a.get("first_score"), r["score"])
        )
    hit = qualifies(side, a["signal_price"], a["peak"])
    if hit and a["peak_ms"] < a["signal_ms"] - QUARTER:
        raise ValueError(("target before entry bar", r["event"]))
    prefix = Path(CLOCKS[r["clock"]]) / r["model"]
    if r["clock"] == "15m" and r["model"] == "M1-A":
        old = lookup[r["event"]]
        for key, k in [
            ("msb", "msb"),
            ("sweep_price", "sweep_low"),
            ("signal_ms", "signal_ms"),
            ("signal_price", "signal_price"),
            ("retest_ms", "retest_ms"),
            ("retest_price", "retest_low"),
            ("peak", "peak"),
            ("peak_ms", "peak_ms"),
            ("score", "score"),
        ]:
            if a[key] != float(old[k]):
                raise ValueError((r["event"], key, a[key], old[k]))
        if hit != bool(old["image"]):
            raise ValueError(("Changed TP selection", r["event"]))
        if hit:
            a["image"] = str(prefix / old["image"])
    elif hit:
        path = Path(r["path"])
        with Image.open(path) as im:
            if im.format != "PNG" or im.height != 1450 or im.width < 2710:
                raise ValueError(path)
            im.verify()
        a["image"] = str(path.relative_to(root))
    elif Path(r["path"]).is_file():
        raise ValueError(("Below cutoff", r["path"]))
    return a


def render(exe, root, cache=None, workers=3, hourly=None):
    root = root.resolve()
    for clock in CLOCKS.values():
        for m in MODELS:
            (root / clock / m).mkdir(parents=True, exist_ok=True)
    old_subset(root)
    lookup = original()
    work = groups()
    client = replay.audit.base.History()
    if cache is None:
        cache = load(work, client)
    if hourly is None:
        hourly = contexts(cache, client)
    logs = root / ".labels"
    logs.mkdir(exist_ok=True)

    def run(batch):
        count = 0
        problems = []
        with subprocess.Popen(
            [exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        ) as proc:
            try:
                for key in batch:
                    sym, l, h = key
                    dest = logs / f"{sym}_{l}.json"
                    if dest.exists():
                        continue
                    try:
                        if key not in cache:
                            cache[key] = (
                                "okx15",
                                replay.audit.okx_intraday(client, sym, l, h, 15),
                            )
                        source, bars = cache[key]
                        p = packet(key, work[key], bars, root)
                        p.update(native_context(hourly[sym], l + WARM, h))
                        proc.stdin.write(json.dumps(p, allow_nan=False) + "\n")
                        proc.stdin.flush()
                        line = proc.stdout.readline()
                        if not line:
                            raise RuntimeError(("renderer closed", key, proc.poll()))
                        labels = json.loads(line)
                        if len(labels) != len(p["rows"]):
                            raise ValueError((key, "incomplete response"))
                        checked = [
                            annotate(p, bars, r, a, source, lookup, root)
                            for r, a in zip(p["rows"], labels)
                        ]
                        dest.write_text(json.dumps(checked, allow_nan=False))
                        count += len(checked)
                        if count // 100 != (count - len(checked)) // 100:
                            print(sym, count, "records in worker", flush=True)
                    except (ValueError, KeyError, FileNotFoundError, TypeError) as err:
                        problems.append([key, str(err)])
                        if len(problems) <= 3:
                            print("Check", key, str(err)[:600], flush=True)
            finally:
                proc.stdin.close()
            if proc.wait():
                raise RuntimeError("abnormal renderer exit")
        return problems

    keys = sorted(work)
    errors = []
    with ThreadPoolExecutor(workers) as pool:
        results = [pool.submit(run, keys[i::workers]) for i in range(workers)]
        for f in as_completed(results):
            errors.extend(f.result())
    if errors:
        (logs / "issues.txt").write_text(json.dumps(errors, indent=2))
        raise ValueError(f"{len(errors)} packet failures")
    print("Checked", len(keys), "instrument-weeks", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", required=True, type=Path)
    parser.add_argument("--out", default=FOLDER, type=Path)
    args = parser.parse_args()
    render(args.exe, args.out)
