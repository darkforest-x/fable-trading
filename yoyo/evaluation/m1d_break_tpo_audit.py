"""Rebuild the registered M1-D TPO rows via an independent interval matrix.

OKX 15m candles are read in memory, Binance uses the parent's 5m bars. The
context export records only observable structure and does not filter orders.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.evaluation import m1d_break_tpo as base
from yoyo.evaluation.btc_weekly_tpo_magnet import digest

ROOT, S, BLOCK = base.ROOT, base.S, base.BLOCK
SRC = ROOT / "results"
GRID = np.arange(80)
SHIFTS = (GRID[None, :] - GRID[:, None]) % 80


def rebuild(bars):
    """Fixed-point OHLC blocks, each covering a row at most once."""
    low, high = int(min(bars[:, 2])), int(max(bars[:, 1]))
    span = high - low
    if span <= 0:
        raise ValueError("Flat profile")
    left = 80 * low + GRID * span
    active = (80 * bars[:, 1, None] >= left) & (
        (80 * bars[:, 2, None] < left + span) | (GRID == 79)
    )
    counts = active.sum(0)
    poc = min(range(80), key=lambda i: (-counts[i], abs(i - 39.5), i))
    a = b = poc
    while 10 * counts[a : b + 1].sum() < 7 * counts.sum():
        if b == 79 or (a > 0 and counts[a - 1] > counts[b + 1]):
            a -= 1
        else:
            b += 1
    singles = (
        (counts == 1)
        & np.maximum.accumulate(counts > 1)
        & np.maximum.accumulate((counts > 1)[::-1])[::-1]
    )
    return counts, poc, int(left[a]), int(left[b] + span), singles, left, span


def geometry(mask, left, span, bottom, top):
    """Positive-width intersection with any band. Exact shift-null fraction."""
    band = np.zeros(80, dtype=bool)
    for lo, hi in zip(bottom, top):
        if hi > lo:
            band |= (left < 80 * hi) & (left + span > 80 * lo)
    overlaps = mask[SHIFTS[:, band]].any(axis=1)
    return bool(overlaps[0]), float(overlaps.mean())


def inspect(row, bars, start):
    """Reconcile the first post-Monday breach and profile using MSB-bounded OHLC."""
    if (
        start + len(bars) * BLOCK != row.confirm_ms
        or hashlib.sha256(bars.astype("<i8").tobytes()).hexdigest() != row.prefix_sha256
    ):
        return {"status": "prefix_mismatch"}
    monday = bars[:48]
    high = int(monday[:, 1].max())
    index = next(i for i in range(48, len(bars)) if bars[i, 1] > high)
    counts, poc, lo, hi, mask, left, span = rebuild(bars[index:])
    assert start + BLOCK * index == row.first_block_ms
    assert np.array_equal(counts, np.fromstring(row.heat, dtype=int, sep=","))
    assert row.poc_row == poc and row.selected == (2 * left[poc] + span <= 160 * high)
    assert (
        row.internal_singles == mask.sum()
        and row.val == lo / (80 * S)
        and row.vah == hi / (80 * S)
    )
    _, mpoc, mlo, mhi, _, ml, ms = rebuild(monday)
    state = "higher" if lo > mhi else "lower" if hi < mlo else "overlap"
    origin = (row.sweep_ms - start) // BLOCK - 2
    hour = bars[origin:].reshape(-1, 2, 4)
    bottom, top = hour[2:, :, 1].max(1), hour[:-2, :, 2].min(1)
    valid = bottom < top
    fvg_hit, fvg_null = geometry(mask, left, span, bottom[valid], top[valid])
    supply_hit, supply_null = geometry(
        mask, left, span, [round(row.anchor * S)], [round(row.sweep_high * S)]
    )
    return {
        "status": "verified",
        "first_block_ms": start + index * BLOCK,
        "mon_poc": (2 * ml[mpoc] + ms) / (160 * S),
        "mon_val": mlo / (80 * S),
        "mon_vah": mhi / (80 * S),
        "va_migration": state,
        "single_bins": ",".join(map(str, GRID[mask])),
        "has_single": bool(mask.any()),
        "fvg_count": int(valid.sum()),
        "fvg_hit": fvg_hit,
        "fvg_null": fvg_null,
        "supply_hit": supply_hit,
        "supply_null": supply_null,
    }


def okx_intraday(client, sym, start, end, minutes=15):
    """Independent OKX sub-30m source. Never write candles or bridge a time gap."""
    import requests

    if not hasattr(client.local, "session"):
        client.local.session = requests.Session()
    rows = []
    cursor = end
    while cursor > start:
        for attempt in range(5):
            with client.lock:
                time.sleep(max(0, client.next_call - time.monotonic()))
                client.next_call = time.monotonic() + 0.17
            try:
                r = client.local.session.get(
                    base.URL,
                    params={
                        "instId": sym,
                        "bar": f"{minutes}m",
                        "after": int(cursor),
                        "limit": 300,
                    },
                    timeout=12,
                )
                r.raise_for_status()
                data = r.json()
                if data["code"] == "0":
                    break
            except (ValueError, requests.RequestException):
                pass
            time.sleep(2**attempt)
        else:
            return None
        chunk = data["data"]
        if not chunk or int(chunk[-1][0]) >= cursor:
            return None
        rows.extend(x[:5] for x in chunk if int(x[0]) >= start and x[8] == "1")
        cursor = int(chunk[-1][0])
    return np.array(rows[::-1], dtype=float)


def verify(venue):
    filename = f"orders_{venue}.csv.gz"
    receipt = json.loads((SRC / "receipt.json").read_text())
    assert digest(SRC / filename) == receipt["sha256"][filename]
    orders = pd.read_csv(SRC / filename, float_precision="round_trip")
    wave, pair, _ = base.prev.inputs(venue)
    for key in [
        "net_r",
        "gross_r",
        "control",
        "excess",
        "fee_r",
        "stop",
        "entry",
        "target",
        "end_ms",
        "exit_ms",
    ]:
        assert (
            orders.set_index("trade_id")[key]
            .sort_index()
            .equals(pair.set_index("trade_id")[key].sort_index())
        )
    coords = base.prev.KEYS
    keep = coords + [
        "trade_id",
        "review",
        "heat",
        "selected",
        "first_block_ms",
        "prefix_sha256",
        "poc_row",
        "val",
        "vah",
        "internal_singles",
        "sweep_high",
    ]
    events = orders[keep].merge(wave[coords + ["anchor"]], on=coords, validate="1:1")
    assert len(events) == len(orders)
    client = base.History()

    def worker(job):
        sym, part = job
        if venue == "um632":
            t, raw = base.parent.load_data(
                venue, sym, base.parent.ms(base.CFG["end"][venue])
            )
        records = []
        for week, group in part.groupby("week"):
            start, end = base.prev.bounds(week)[1], int(group.confirm_ms.max())
            if venue == "um632":
                i, j = t.searchsorted([start, end])
                mat = np.column_stack([t[i:j]] + [v[i:j] for v in raw])
                factor = 6
            else:
                mat = okx_intraday(client, sym, start, end)
                factor = 2
            if (
                mat is None
                or not len(mat)
                or not np.array_equal(mat[:, 0], np.arange(start, end, BLOCK // factor))
            ):
                records.extend(
                    {"trade_id": k, "status": "missing_audit"} for k in group.trade_id
                )
                continue
            b = np.rint(mat[:, 1:].reshape(-1, factor, 4) * S).astype(np.int64)
            half = np.column_stack(
                [b[:, 0, 0], b[:, :, 1].max(1), b[:, :, 2].min(1), b[:, -1, 3]]
            )
            for row in group.itertuples():
                n = (row.confirm_ms - start) // BLOCK
                records.append(
                    dict(trade_id=row.trade_id, **inspect(row, half[:n], start))
                )
        return records

    jobs = list(events.groupby("symbol"))
    rows = []
    with ThreadPoolExecutor(max_workers=5 if venue == "okx26" else 2) as pool:
        for i, batch in enumerate(pool.map(worker, jobs), 1):
            rows.extend(batch)
            if i % 5 == 0 and venue == "okx26":
                print(venue, i, len(rows), flush=True)
    context = events[
        ["trade_id", "week", "symbol", "split", "review", "confirm_ms", "anchor"]
    ].merge(pd.DataFrame(rows), on="trade_id", validate="1:1")
    old = ROOT.parent / "exp-m1d-fvg-retest-okx26-um632-20261215-v1" / "results"
    name = f"events_{venue}.csv.gz"
    assert (
        digest(old / name)
        == json.loads((old / "receipt.json").read_text())["sha256"][name]
    )
    fvg = pd.read_csv(old / name, usecols=["trade_id", "gaps"])
    checked = context[~context.review & context.status.eq("verified")].merge(
        fvg, on="trade_id", validate="1:1"
    )
    assert len(checked) == sum(~context.review & context.status.eq("verified"))
    assert checked.gaps.eq(checked.fvg_count).all()
    detail = {}
    for split, g in checked.groupby("split"):
        z = g[g.has_single.eq(True)]
        detail[split] = {
            "n": len(g),
            "migration": g.va_migration.value_counts().to_dict(),
            "with_internal_singles": len(z),
        }
        for target, x in [("supply", z), ("fvg", z[z.fvg_count.gt(0)])]:
            detail[split][target] = {
                "eligible": len(x),
                "overlap": int(x[target + "_hit"].sum()),
                "shift_null": x[target + "_null"].mean(),
            }
    return context, {
        "validation": context.status.value_counts().to_dict(),
        "standard": detail,
    }


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--subdir", default="audit")
    folder = cli.parse_args().subdir
    if Path(folder).name != folder or folder in ("", ".", ".."):
        raise ValueError("Invalid output")
    out = ROOT / folder
    out.mkdir()
    report = {
        "builder": digest(Path(__file__)),
        "config": digest(ROOT / "audit_config.json"),
        "receipt": digest(SRC / "receipt.json"),
        "generator_commit": subprocess.check_output(
            ["git", "log", "-1", "--format=%H", "--", __file__], text=True
        ).strip(),
    }
    for venue in ("um632", "okx26"):
        context, report[venue] = verify(venue)
        print(venue, report[venue], flush=True)
        context.to_csv(
            out / f"context_{venue}.csv.gz",
            index=False,
            compression={"method": "gzip", "mtime": 0},
        )
    report["sha256"] = {p.name: digest(p) for p in sorted(out.iterdir())}
    report["generated_at"] = datetime.now(timezone.utc).isoformat()
    base.write(out / "checks.json", report)


if __name__ == "__main__":
    main()
