"""Scan only the retest depth on frozen strict M1-D candidates, using VectorBT.

A window starts at the first 5m open after the closed MSB, never at the
previous close. The previous study owns prices, geometry and native fills.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

ACTIVE = Path(__file__).resolve().parents[2] / "experiments/active"
OUT = ACTIVE / "exp-playbook-m1d-depth-632-20261214-v1"
CFG = json.loads((OUT/"config.json").read_text())
PARENT = ACTIVE / CFG["parent"]
BASE = json.loads((PARENT/"config.json").read_text())
SHARED = ACTIVE / BASE["source"]
M5 = 300_000
N = 144
KEY = ["symbol", "week_key"]
ORDER = KEY + ["entry_ms", "end_ms", "entry", "stop", "opp_target"]


def archived(name):
    path = PARENT / (name + "_632.parquet")
    digest = json.loads((PARENT/"summary.json").read_text())["files"][path.name]
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Changed v0.1 input: {name}")
    return pd.read_parquet(path)


def candidates():
    s = archived("structures")
    s = s[(s["mode"] == "strict") & s.eligible].sort_values(KEY).reset_index(drop=True)
    if (len(s) != 15938 or s.duplicated(KEY).any() or
            not ((s.confirm_open < s.msb_price) & (s.confirm_close < s.msb_price)
                 & (s.confirm_close_ms % 3600000 == 0)).all()):
        raise ValueError("Unexpected strict universe")
    return s


def windows(job):
    """Read up to 144 contiguous post-confirmation 5m bars per frozen event."""
    sym, tick, dec, start, end = job
    spec = importlib.util.spec_from_file_location("lt", SHARED/"lib_trendline.py")
    lt = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lt)
    with np.load(SHARED/"data_5m"/f"{sym}.npz") as z:
        t = z["ts"]
        expected = start[:, None] + M5*np.arange(N)
        idx = t.searchsorted(start)[:, None] + np.arange(N)
        active = expected + M5 < end[:, None]
        idx = np.where(active, idx, 0)
        if not (t[idx][active] == expected[active]).all():
            raise ValueError(f"Missing post-MSB bar {sym}")
        prices = lt.snap_ohlc_to_tick(*(z[k][idx] for k in ("open", "high", "low", "close")), tick, dec)
        return np.where(active[None, :, :], np.stack(prices), np.nan)


def rejection_masks(ohlc, edge, sweep, mid, stop, percent, *, tick=None):
    """Return valid touch and rejection masks per completed 15m block.

    A touch remains armed through later red closes. A stop or mid touch
    cancels the entire current block and all later blocks. NaN means expiry.
    """
    o, h, l, c = ohlc
    live = np.logical_and.accumulate((l > mid) & (h < stop), axis=1)
    if tick is None:
        # Keep the exact legacy float comparison for v0.1 parity.
        hit = h >= edge + (percent / 100.) * (sweep - edge)
    else:
        # Compare scaled integer ticks without rounding the threshold to a price.
        def ticks(x):
            q = np.where(np.isfinite(x), x, 0.) / tick
            if np.any(np.abs(q-np.rint(q)) > 1e-6) or np.max(np.abs(q)) > 1e15:
                raise ValueError("Price not representable on the instrument grid")
            return np.rint(q).astype(np.int64)

        top, bottom = ticks(sweep), ticks(edge)
        hit = 100 * (ticks(h)-bottom) >= percent * (top-bottom)
    touched = np.logical_or.accumulate(hit & live, axis=1)
    last = c[:, 2::3]
    reject = (touched[:, 2::3] & live[:, 2::3] & (last < o[:, ::3])
              & (last < edge) & (last > mid))
    return touched, reject


def scan(exact_ticks=False):
    import vectorbt as vbt

    if (vbt.__version__ != "1.2.0" or CFG["source_time_ms"] != BASE["source_time_ms"]
            or CFG["seed"] != BASE["seed"]):
        raise ValueError("Unexpected engine or parent parameters")
    s = candidates()
    meta = pd.read_csv(SHARED/"universe_manifest.csv").query("pool == 'main632'").set_index("symbol")
    if len(meta) != 632 or not meta.index.is_unique:
        raise ValueError("Unexpected pool")
    s["tick"] = s.symbol.map(meta.tick)
    jobs = [(sym, float(meta.at[sym,"tick"]), int(meta.at[sym,"dec"]),
             g.confirm_close_ms.to_numpy(dtype=np.int64), g.end_ms.to_numpy(dtype=np.int64))
            for sym, g in s.groupby("symbol", sort=False)]
    with ProcessPoolExecutor(max_workers=6) as pool:
        chunks = []
        for n, part in enumerate(pool.map(windows, jobs), 1):
            chunks.append(part)
            if n % 150 == 0:
                print(f"Windows {n}/{len(jobs)}", flush=True)
    bars = np.concatenate(chunks, axis=1)
    del chunks
    edge, sweep, mid, stop = (s[[k]].to_numpy() for k in ("mon_h","sweep_extreme","mid","stop"))
    frames = []
    for pct in CFG["depths_pct"]:
        touched, rejected = rejection_masks(bars, edge, sweep, mid, stop, pct,
                                            tick=s[["tick"]].to_numpy() if exact_ticks else None)
        first = pd.DataFrame(rejected.T).vbt.signals.first().to_numpy().T
        mask = first.any(axis=1)
        col = first.argmax(axis=1)*3 + 2
        px = bars[3, np.arange(len(s)), col]
        risk = s.stop.to_numpy() - px
        eps = s.tick.to_numpy() * (1 - 1e-7)
        valid = (mask & (risk/px >= .004) & (risk/px <= .12)
                 & (np.minimum.reduce([risk, px-mid[:,0], px-s.opp_target.to_numpy()]) >= eps))
        g = s.drop(columns=["entry_ms","entry","risk","status","mode"]).copy()
        g["depth"] = pct
        g["touch"] = touched.any(axis=1)
        g["rejected"] = mask
        g["status"] = np.select([valid, mask, g.touch], ["fill", "entry_geometry", "no_rejection"],
                                default="no_valid_touch")
        g["entry_ms"] = np.where(valid, g.confirm_close_ms + (col+1)*M5, np.nan)
        g["entry"] = np.where(valid, px, np.nan)
        g["risk"] = np.where(valid, risk, np.nan)
        if pct == CFG["baseline"] and not exact_ticks:
            fields = ["status","entry_ms","entry","risk"]
            pd.testing.assert_frame_equal(g.loc[valid, fields], s.loc[s.status=="fill", fields],
                                          check_exact=True, check_dtype=False)
            if not (mask == s.status.isin(["fill","entry_geometry"])).all():
                raise ValueError("Parent rejection mismatch")
        frames.append(g)
        print(pct, g.status.value_counts().to_dict(), flush=True)
    all_rows = pd.concat(frames, ignore_index=True)
    stem = "ticks_signals_632" if exact_ticks else "signals_632"
    temp = OUT/(stem+".partial")
    all_rows.to_parquet(temp, index=False)
    temp.replace(OUT/(stem+".parquet"))


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exact-ticks", action="store_true")
    scan(parser.parse_args().exact_ticks)
