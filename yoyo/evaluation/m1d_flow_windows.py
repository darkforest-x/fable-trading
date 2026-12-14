"""Single-variable M1-D screens from the local Binance USD-M flow panel.

Fifteen-minute taker amounts are visible only at bar close. OI uses an
explicit five-minute lag proxy. These features never read the Deep bar.
Order and random-control outcomes are inherited from the frozen ledger.
"""

from __future__ import annotations

import argparse
import json
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.evaluation import m1d_structure_filters as filters

EXPS = [
    filters.BASE / f"exp-m1d-{key}-um12-20261215-v1" for key in ["cvd", "oi", "taker"]
]
CONFIGS = [json.loads((p / "config.json").read_text()) for p in EXPS]
CFG = CONFIGS[0]
ROOT = Path(CFG["source"])
M5 = 300000
Q = 3 * M5
H = 4 * Q


def stamp(ms, pattern):
    return pd.Timestamp(ms, unit="ms", tz="UTC").strftime(pattern)


class Panel:
    """Read only the UTC days and months needed for closed decision prefixes."""

    def __init__(self):
        self.files = {}
        self.read = lru_cache(maxsize=20)(self._read)

    def _read(self, symbol, key, oi):
        name = "metrics" if oi else "klines15m"
        tag = "metrics" if oi else "15m"
        path = ROOT / name / symbol / f"{symbol}-{tag}-{key}.zip"
        if not path.exists():
            self.files[str(path)] = None
            return pd.DataFrame()
        stat = path.stat()
        if oi:
            frame = pd.read_csv(
                path, usecols=["create_time", "symbol", "sum_open_interest"]
            )
            if not frame.symbol.eq(symbol).all():
                raise ValueError(f"Symbol mismatch: {path}")
            frame.index = (
                pd.to_datetime(frame.create_time, utc=True).astype("int64") // 1_000_000
            )
        else:
            frame = pd.read_csv(
                path,
                usecols=[
                    "open_time",
                    "close_time",
                    "volume",
                    "taker_buy_volume",
                    "close",
                ],
            )
            frame.index = frame.open_time
            if not (frame.close_time == frame.open_time + Q - 1).all():
                raise ValueError(f"Quarter boundary: {path}")
        if not frame.index.is_unique:
            raise ValueError(f"Duplicate flow rows: {path}")
        reordered = not frame.index.is_monotonic_increasing
        if reordered:
            frame = frame.sort_index()
        self.files[str(path)] = {
            "reordered": reordered,
            "bytes": stat.st_size,
            "mtime_ns": stat.st_mtime_ns,
            "rows": len(frame),
        }
        return frame

    def interest(self, symbol, ms):
        sample = ms - M5
        data = self.read(symbol, stamp(sample, "%Y-%m-%d"), True)
        if sample not in data.index:
            return None
        value = float(data.at[sample, "sum_open_interest"])
        return value if np.isfinite(value) and value > 0 else None

    def bars(self, symbol, start, end):
        keys = sorted({stamp(ms, "%Y-%m") for ms in range(start, end, Q)})
        chunks = [self.read(symbol, key, False) for key in keys]
        return (
            pd.concat(
                [x.loc[(x.index >= start) & (x.index < end)] for x in chunks if len(x)]
            )
            if any(len(x) for x in chunks)
            else pd.DataFrame()
        )


def signed(frame, start, end, close):
    """Sum base taker buys less sells over exact bar opens in [start,end)."""
    if start >= end or start % Q or end % Q:
        raise ValueError("Misaligned flow window")
    if not len(frame):
        return None
    z = frame.loc[(frame.index >= start) & (frame.index < end)]
    if not np.array_equal(z.index.to_numpy(), np.arange(start, end, Q)):
        return None
    if not np.isclose(z.close.iat[-1], close, rtol=1e-10, atol=1e-13):
        raise ValueError((end, z.close.iat[-1], close, "15m and 5m close disagree"))
    volume = z.volume.to_numpy()
    buy = z.taker_buy_volume.to_numpy()
    if (
        not np.isfinite(volume + buy).all()
        or (buy < 0).any()
        or (volume < buy).any()
        or volume.sum() <= 0
    ):
        return None
    return float((2 * buy - volume).sum()), float(volume.sum())


def tag_flow(frame, start, end, close):
    values = signed(frame, start, end, close)
    if values is None:
        return {"selected": None, "category": "missing_quarters", "window_ms": start}
    delta, volume = values
    return {
        "selected": delta < 0,
        "category": "net_sell" if delta < 0 else "other",
        "window_ms": start,
        "delta": delta,
        "base_volume": volume,
        "taker_buy_share": (1 + delta / volume) / 2,
    }


def tag_oi(panel, symbol, start, end):
    first, last = (panel.interest(symbol, x) for x in (start, end))
    label = {
        "first_ms": start - M5,
        "last_ms": end - M5,
        "oi_start": first,
        "oi_end": last,
    }
    if first is None or last is None:
        return {**label, "selected": None, "category": "missing_snapshot"}
    return {
        **label,
        "selected": last > first,
        "category": "rising" if last > first else "other",
    }


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--subdir", default="results")
    args = parser.parse_args()
    for cfg in CONFIGS:
        if any(
            cfg[k] != CFG[k]
            for k in (
                "universe",
                "source",
                "flow_start",
                "flow_end",
                "parent",
                "labels",
                "split",
            )
        ):
            raise ValueError("Mismatched inputs")
    if not all((ROOT / name).is_dir() for name in ["metrics", "klines15m"]):
        raise FileNotFoundError(ROOT)
    std, _ = filters.standard("um632")
    population = std[std.symbol.isin(CFG["universe"])]
    start, end = [
        int(pd.Timestamp(CFG[k]).timestamp() * 1000) for k in ["flow_start", "flow_end"]
    ]
    cohort = population[population.sweep_ms.ge(start) & population.confirm_ms.le(end)]
    panel = Panel()
    results = [[] for _ in CONFIGS]
    for r in cohort.sort_values(["symbol", "confirm_ms"]).itertuples():
        sw, k = r.sweep_ms, r.confirm_ms
        if not (sw % H == 0 and k % H == 0 and sw < k < r.entry_ms):
            raise ValueError("Unclosed prefix")
        frame = panel.bars(r.symbol, sw, k)
        tags = [
            tag_flow(frame, sw, k, r.msb_close),
            tag_oi(panel, r.symbol, sw, k),
            tag_flow(frame, k - H, k, r.msb_close),
        ]
        for rows, tag in zip(results, tags):
            rows.append({"trade_id": r.trade_id, **tag})
    for folder, rows, cfg in zip(EXPS, results, CONFIGS):
        source = "metrics" if cfg["feature"] == "oi" else "klines15m"
        files = {k: v for k, v in sorted(panel.files.items()) if f"/{source}/" in k}
        if not any(files.values()):
            raise ValueError(f"No usable {source} archives")
        data = cohort[
            [
                "trade_id",
                "symbol",
                "week",
                "split",
                "sweep_ms",
                "confirm_ms",
                "entry_ms",
                "msb_close",
                "entry",
                "stop",
                "target",
                "net_r",
                "gross_r",
                "fee_r",
                "reason",
                "ambiguous",
                "interrupted",
                "source",
                "draws",
                "control",
                "excess",
                "stress_r",
                "funded",
                "control_funded",
                "control_stress",
            ]
        ].merge(pd.DataFrame(rows), on="trade_id", validate="1:1")
        audit = {
            "files": files,
            "standard_um632": len(std),
            "panel_symbols": len(population),
            "in_archive_time": len(cohort),
            "unavailable_time": len(population) - len(cohort),
        }
        filters.save(
            folder, folder / args.subdir, {"um12": data}, Path(__file__), audit
        )


if __name__ == "__main__":
    run()
