"""Test a causal Monday-high TPO screen on immutable V3 Deep native orders.

The Binance archive is the parent's 5m source. For OKX, recover the missing
intraday path from public 30m history in memory and reconcile archived levels.
Only derived profile features and original matched fills are persisted.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.evaluation import m1d_structure_filters as filters
from yoyo.evaluation import m1d_weekly_npoc as prev
from yoyo.evaluation.btc_weekly_tpo_magnet import digest, profile
from yoyo.research_workspace import m1_touch as parent
from yoyo.research_workspace.m1_touch_stats import metrics

ROOT = Path("experiments/active/exp-m1d-break-tpo-okx26-um632-20261222-v1")
CFG = json.loads((ROOT / "config.json").read_text())
BLOCK = 1_800_000
S = prev.SCALE
URL = "https://www.okx.com/api/v5/market/history-candles"


def distribution(bars):
    """Closed 30m OHLC from breach through MSB. Return 80 TPO rows and VA."""
    low, high, counts, row, _ = profile(bars, 80, 1)
    a, b = filters.area(counts, row)
    repeated = np.flatnonzero(counts >= 2)
    singles = np.flatnonzero(counts == 1)
    if len(repeated):
        singles = singles[(singles > repeated[0]) & (singles < repeated[-1])]
    else:
        singles = []
    center = 160 * low + (2 * row + 1) * (high - low)
    stats = {
        "blocks": len(bars),
        "poc_row": row,
        "peak_count": int(counts[row]),
        "tied_rows": int((counts == counts[row]).sum()),
        "poc": center / (160 * S),
        "val": (80 * low + a * (high - low)) / (80 * S),
        "vah": (80 * low + (b + 1) * (high - low)) / (80 * S),
        "floor": low / S,
        "ceiling": high / S,
        "internal_singles": len(singles),
        "heat": ",".join(map(str, counts)),
    }
    return center, stats


def label(t, bars, row):
    """30m open ms + scaled OHLC from NY Monday through closed 1H MSB only."""
    start = prev.bounds(row.week)[1]
    end = row.confirm_ms
    sw = (row.sweep_ms - start) // BLOCK
    if (
        end % (2 * BLOCK)
        or row.sweep_ms % (2 * BLOCK)
        or not 48 <= sw <= (end - start) // BLOCK - 2
    ):
        raise ValueError("Invalid sweep or MSB")
    a, b = t.searchsorted([start, end])
    if not np.array_equal(t[a:b], np.arange(start, end, BLOCK)):
        return {"category": "gap", "selected": None}
    prefix = bars[a:b]
    expected = [
        round(v * S) for v in (row.mon_high, row.mon_low, row.sweep_high, row.msb_close)
    ]
    observed = [
        prefix[:48, 1].max(),
        prefix[:48, 2].min(),
        prefix[sw : sw + 2, 1].max(),
        prefix[-1, 3],
    ]
    if expected != observed:
        return {"category": "anchor_mismatch", "selected": None}
    high = expected[0]
    if expected[2] <= high:
        raise ValueError("Missing Monday-high sweep")
    first = 48 + int(np.flatnonzero(prefix[48:, 1] > high)[0])
    window = prefix[first:]
    if window[:, 1].max() - window[:, 2].min() < 80:
        return {"category": "unresolved_precision", "selected": None}
    center, info = distribution(window)
    keep = center <= 160 * high
    return dict(
        selected=keep,
        category="inside" if keep else "above",
        first_block_ms=int(start + first * BLOCK),
        prefix_sha256=hashlib.sha256(prefix.astype("<i8").tobytes()).hexdigest(),
        **info,
    )


def aggregate(t, raw, start, end):
    """Make complete, aligned 30m blocks from one 5m prefix, preserving gaps."""
    i, j = t.searchsorted([start, end])
    times = t[i:j]
    if not np.array_equal(times, np.arange(start, end, parent.STEP)):
        return np.array([], dtype=np.int64), None
    o, h, l, c = [x[i:j].reshape(-1, 6) for x in raw]
    prices = np.column_stack((o[:, 0], h.max(1), l.min(1), c[:, -1]))
    return times[::6], scaled(prices)


def scaled(values):
    o, h, l, c = values.T
    if (
        not np.isfinite(values).all()
        or np.any(values <= 0)
        or np.any(values >= 1e6)
        or np.any(l > np.minimum(o, c))
        or np.any(h < np.maximum(o, c))
    ):
        raise ValueError("Bad OHLC")
    return np.rint(values * S).astype(np.int64)


class History:
    """Limit all workers together. Use the public OKX endpoint without credentials."""

    def __init__(self):
        self.lock = threading.Lock()
        self.local = threading.local()
        self.next_call = 0.0

    def page(self, symbol, end):
        import requests

        if not hasattr(self.local, "client"):
            self.local.client = requests.Session()
        for attempt in range(5):
            with self.lock:
                time.sleep(max(0, self.next_call - time.monotonic()))
                self.next_call = time.monotonic() + 0.18
            try:
                response = self.local.client.get(
                    URL,
                    timeout=12,
                    params={
                        "instId": symbol,
                        "bar": "30m",
                        "after": int(end),
                        "limit": 300,
                    },
                )
                response.raise_for_status()
                doc = response.json()
                if doc["code"] == "0":
                    return doc["data"]
                if doc["code"] in ("51001", "51014"):
                    return []
            except (requests.RequestException, ValueError):
                pass
            time.sleep(2**attempt)
        raise RuntimeError(f"OKX request failed: {symbol} before {end}")

    def window(self, symbol, start, end):
        batches = []
        cursor = end
        while cursor > start:
            page = self.page(symbol, cursor)
            if not page:
                break
            stamps = [int(r[0]) for r in page]
            if stamps[0] >= cursor or np.any(np.diff(stamps) >= 0):
                raise ValueError("Non-monotone OKX history page")
            batches.extend(r[:5] for r in page if r[8] == "1" and int(r[0]) >= start)
            cursor = stamps[-1]
        if not batches:
            return np.array([], dtype=np.int64), None
        arr = np.asarray(batches[::-1], dtype=float)
        return arr[:, 0].astype(np.int64), scaled(arr[:, 1:])


def ledger(venue):
    """Validate native controls and reconcile the two frozen outside labels."""
    w, p, cov = prev.inputs(venue)
    folder = prev.EXP / "results"
    labels = folder / f"events_{venue}.csv.gz"
    evidence = json.loads((folder / "receipt.json").read_text())
    if (
        digest(labels) != evidence["sha256"][labels.name]
        or digest(parent.OUT / "provenance.json")
        != evidence["parent_provenance_sha256"]
    ):
        raise ValueError("Source drift")
    event = pd.read_csv(labels, float_precision="round_trip")
    keys = prev.KEYS + ["status"]
    check = w[keys].merge(event[keys], how="outer", indicator=True, validate="1:1")
    if not check._merge.eq("both").all():
        raise ValueError("Unmatched native wave")
    prior = ROOT.parent / CFG["prior_behavior"] / "results"
    speed = prior / f"orders_{venue}.csv.gz"
    if (
        digest(speed)
        != json.loads((prior / "receipt.json").read_text())["sha256"][
            "results/" + speed.name
        ]
    ):
        raise ValueError("Changed behavior labels")
    desc = pd.read_csv(speed, usecols=["trade_id", "group", "old_review"])
    use = prev.KEYS + ["mon_high", "mon_low", "sweep_high", "msb_close", "review"]
    g = event[event.status.eq("fill")][use].merge(p, on=prev.KEYS, validate="1:1")
    g = g.merge(desc, on="trade_id", validate="1:1")
    if len(g) != len(p) or len(g) != len(desc) or not g.review.eq(g.old_review).all():
        raise ValueError("Incomplete order or different review population")
    return g, cov, event


def compute(venue, g, cov):
    history = History()

    def worker(job):
        sym, part = job
        if venue == "um632":
            data = parent.load_data(venue, sym, parent.ms(CFG["end"][venue]))
            t = data[0]
            meta = cov[sym]
            if (len(t), t[0], t[-1], int((np.diff(t) != parent.STEP).sum())) != (
                meta.bars,
                meta.first,
                meta.last,
                meta.gaps,
            ) or np.any(np.diff(t) <= 0):
                raise ValueError(f"Clock drift: {sym}")
        records = []
        for week, batch in part.groupby("week"):
            start, end = prev.bounds(week)[1], int(batch.confirm_ms.max())
            if venue == "okx26":
                stamp, bars = history.window(sym, start, end)
            else:
                stamp, bars = aggregate(*data, start, end)
            for r in batch.itertuples():
                records.append(dict(trade_id=r.trade_id, **label(stamp, bars, r)))
        return records

    records = []
    columns = [
        "symbol",
        "week",
        "trade_id",
        "sweep_ms",
        "confirm_ms",
        "mon_high",
        "mon_low",
        "sweep_high",
        "msb_close",
    ]
    jobs = list(g[columns].groupby("symbol"))
    with ThreadPoolExecutor(max_workers=5 if venue == "okx26" else 2) as pool:
        for i, rows in enumerate(pool.map(worker, jobs), 1):
            records.extend(rows)
            if i % (4 if venue == "okx26" else 100) == 0 or i == len(jobs):
                print(venue, i, "/", len(jobs), len(records), flush=True)
    return g.merge(pd.DataFrame(records), on="trade_id", how="left", validate="1:1")


def estimates(g):
    """Joint week draws of trade-weighted means, including the nested overlap."""
    out = {}
    for key in ("net_r", "excess"):
        x = g.dropna(subset=[key])
        if (
            not len(x)
            or not x.selected.any()
            or x.selected.all()
            or x.week.nunique() < 2
        ):
            continue
        table = x[[key]].assign(keep=x[key].where(x.selected))
        m = table.groupby(x.week).agg(["sum", "count"]).to_numpy()
        n = len(m)
        weights = np.random.default_rng(CFG["seed"]).multinomial(
            n, np.full(n, 1 / n), size=CFG["draws"]
        )

        def delta(z):
            with np.errstate(invalid="ignore", divide="ignore"):
                return z[:, 2] / z[:, 3] - z[:, 0] / z[:, 1]

        draws = delta(np.einsum("ij,jk->ik", weights, m, optimize=False))
        out[key] = {
            "delta": float(delta(m.sum(0, keepdims=True))[0]),
            "ci": np.nanpercentile(draws, [2.5, 97.5]).tolist(),
            "valid": int(np.isfinite(draws).sum()),
            "weeks": n,
            "selected_weeks": int((m[:, 3] > 0).sum()),
        }
    return out


def cell(z):
    if z.empty:
        return {"n": 0}
    data = metrics(z)
    data.update(
        symbol_weeks=len(z.drop_duplicates(["symbol", "week"])),
        groups=z.group.value_counts().to_dict(),
        without_best_r=z.net_r.drop(index=z.net_r.idxmax()).mean(),
        tied_peaks=int(z.tied_rows.gt(1).sum()),
    )
    return {
        k: None if isinstance(v, float) and not np.isfinite(v) else v
        for k, v in data.items()
    }


def summarize(g, event):
    out = {}
    for split in ("IS", "OOS", "FULL"):
        x = g if split == "FULL" else g[g.split.eq(split)]
        waves = event if split == "FULL" else event[event.split.eq(split)]
        out[split] = {}
        for name, flag in (("standard", False), ("review", True)):
            z = x[x.review.eq(flag)]
            w = waves[waves.review.eq(flag)]
            known = z[z.selected.notna()].copy()
            known["selected"] = known.selected.astype(bool)
            keep = known[known.selected]
            if len(z) != w.status.eq("fill").sum():
                raise ValueError("Wrong fill count")
            out[split][name] = {
                "waves": len(w),
                "wave_status": w.status.value_counts().to_dict(),
                "original": cell(z),
                "categories": z.category.value_counts().to_dict(),
                "unknown": len(z) - len(known),
                "baseline": cell(known),
                "kept": cell(keep),
                "excluded": cell(known[~known.selected]),
                "contrasts": estimates(known) if not flag else {},
            }
    return out


def write(path, data):
    with path.open("x") as stream:
        json.dump(data, stream, indent=2, allow_nan=False, default=lambda z: z.item())
        stream.write("\n")


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--subdir", default="results")
    args = cli.parse_args()
    if (
        Path(args.subdir).name != args.subdir
        or args.subdir in ("", ".", "..")
        or CFG["parent"] != parent.OUT.name
        or CFG["labels"] != prev.EXP.name
        or any(CFG[k] != parent.CFG[k] for k in ("start", "split", "end"))
    ):
        raise ValueError("Invalid output or protocol")
    out = ROOT / args.subdir
    out.mkdir()
    manifest = {
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "generator_commit": subprocess.check_output(
            [
                "git",
                "log",
                "-1",
                "--format=%H",
                "--",
                __file__,
                str(ROOT / "config.json"),
            ],
            text=True,
        ).strip(),
        "versions": [platform.python_version(), np.__version__, pd.__version__],
        "config_sha256": digest(ROOT / "config.json"),
        "builder_sha256": digest(Path(__file__)),
        "parent_provenance": digest(parent.OUT / "provenance.json"),
        "label_receipts": {
            k: digest(ROOT.parent / CFG[k] / "results/receipt.json")
            for k in ("labels", "prior_behavior")
        },
        "okx_read_only": URL,
    }
    totals = {}
    for venue in ("um632", "okx26"):
        g, cov, event = ledger(venue)
        labeled = compute(venue, g, cov)
        if len(labeled) != len(g) or labeled.category.isna().any():
            raise ValueError("Incomplete labels")
        labeled.to_csv(
            out / f"orders_{venue}.csv.gz",
            index=False,
            compression={"method": "gzip", "mtime": 0},
        )
        totals[venue] = summarize(labeled, event)
        write(out / f"summary_{venue}.json", totals[venue])
    checks = [v["OOS"]["standard"]["contrasts"] for v in totals.values()]
    support = all(
        len(c) == 2 and all(i["ci"][0] > 0 for i in c.values()) for c in checks
    )
    manifest.update(
        finished_utc=datetime.now(timezone.utc).isoformat(),
        decision="historical_support_only" if support else "inconclusive",
        sha256={p.name: digest(p) for p in sorted(out.iterdir())},
        training_eligible=False,
        production_eligible=False,
    )
    write(out / "receipt.json", manifest)
    print(manifest["decision"])


if __name__ == "__main__":
    main()
