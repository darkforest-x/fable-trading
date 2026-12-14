"""Single-factor M1-D study. Run with the project Nautilus interpreter.

Inputs: Dec 6 V1/V2 local study modules, frozen opportunity and native fill
ledgers, and their shared USD-M candle pool. No network or live ledger access.
This stage checks parent parity before native execution. A changed experiment
needs a new ID.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import nautilus_trader
import numpy as np
import pandas as pd

from yoyo.research_workspace.m1d_body import scan_week, volatility_bins

ROOT = Path(__file__).resolve().parents[2]
ACTIVE = ROOT / "experiments/active"
OUT = ACTIVE / "exp-playbook-m1d-body-632-20261214-v1"
CFG = json.loads((OUT / "config.json").read_text())
SHARED = ACTIVE / CFG["source"]
CACHE = OUT / "batches"
START, CUT, END = CFG["source_time_ms"]
H, M5 = 3_600_000, 300_000


def load_parent(key, filename):
    path = ACTIVE / CFG[key] / filename
    spec = importlib.util.spec_from_file_location(key, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


v1 = load_parent("signal_parent", "run_backtest.py")
v2 = load_parent("entry_parent", "run_v2_refinement.py")
lt = v1.lt
if (v1.SHARED != SHARED or v2.SHARED != SHARED or
        any((v.IS_START_MS, v.OOS_START_MS, v.OOS_END_MS, v.MAKER_FEE, v.TAKER_FEE)
            != (START, CUT, END, 0.0002, 0.0005) for v in (v1, v2))
        or nautilus_trader.__version__ != "1.231.0"):
    raise ValueError("Parent, execution engine or schedule changed")


def bars(sym, tf, step, tick, decimals):
    with np.load(SHARED / ("data_" + tf) / f"{sym}.npz") as z:
        t = z["ts"]
        n = int(t.searchsorted(END - step, side="right"))
        ts = t[:n]
        if (np.diff(ts) <= 0).any():
            raise ValueError(f"{sym} {tf} out of order")
        prices = lt.snap_ohlc_to_tick(*(z[col][:n] for col in ("open", "high", "low", "close")),
                                      tick, decimals)
    return ts, prices


def derive(sym, tick, decimals):
    """Regenerate V1 bearish E1 geometry, then use V2's exact 5m-to-15m scanner."""
    t, hourly = bars(sym, "1h", H, tick, decimals)
    o, h, l, c = hourly
    _, pivots = v1.precompute_causal_swings_22(t, h, l)
    t5, micro = bars(sym, "5m", M5, tick, decimals)
    cm = t5 + M5
    block = np.r_[0, np.cumsum(np.diff(cm) != M5)]
    eps = tick * (1 - 1e-7)
    out = []
    for w in v1.build_ny_monday_weeks(t, h, l):
        a, b = t.searchsorted([w["ready_ms"], w["expires_ms"]])
        if b - a < 4:
            continue
        for mode in ("original", "strict"):
            hit, flag = scan_week(hourly, pivots, max(2, w["bar_start_i"]), a, b,
                                  w["mon_h"], w["mid"], strict=mode == "strict")
            row = dict(symbol=sym, week_key=w["week_key"], mode=mode, status=flag,
                       mon_h=w["mon_h"], mon_l=w["mon_l"], expires_ms=w["expires_ms"])
            out.append(row)
            if not hit:
                continue
            i, sw, p = hit.bar, hit.sweep, hit.pivot
            ms = int(t[i]) + H
            cut = v1.split_label(ms)
            edge = lt.align_tick(w["mon_h"], tick, decimals, "floor")
            mid = lt.align_tick(w["mid"], tick, decimals, "ceil")
            stop = lt.align_tick(float(h[sw]) * 1.0015, tick, decimals, "ceil")
            target = lt.align_tick(w["mon_l"], tick, decimals, "ceil")
            row.update(split=cut, side=-1, confirm_close_ms=ms, confirm_open=o[i],
                       confirm_close=c[i], confirm_high=h[i], sweep_open_ms=t[sw],
                       msb_open_ms=t[p], msb_price=l[p], msb_source=hit.source,
                       initial_cross_ms=t[hit.crossed]+H, sweep_extreme=h[sw], mid=mid,
                       stop=stop, opp_target=target)
            if cut == "OUT" or not 0.004 <= (stop-edge)/edge <= 0.12 or min(
                    edge-c[i], edge-mid, c[i]-mid) < eps:
                row["status"] = "geometry"
                continue
            j = int(cm.searchsorted(ms))
            if (j+1 >= len(cm) or cm[j] != ms or block[j+1] != block[j]
                    or min(edge-micro[3][j], micro[3][j]-mid, edge-target) < eps):
                row["status"] = "missing_or_grid"
                continue
            k = min(cm.searchsorted(w["expires_ms"], side="right"),
                    block.searchsorted(block[j], side="right")) - 1
            if k <= j:
                row["status"] = "no_horizon"
                continue
            row.update(eligible=True, end_ms=cm[k], status="no_deep_rejection")
            triggers = v2._scan_right_side_triggers(row, j, k, t5, cm, *micro, block, tick)
            for arm, e, px in triggers:
                if arm != CFG["entry_arm"]:
                    continue
                risk = stop - px
                if not 0.004 <= risk/px <= 0.12 or min(risk, px-mid, px-target) < eps:
                    row["status"] = "entry_geometry"
                    break
                row.update(status="fill", entry_ms=cm[e], entry=px, risk=risk)
                break
    return out


def atomic_frame(frame, path):
    temp = path.with_suffix(".partial")
    frame.to_parquet(temp, index=False)
    temp.replace(path)


def run_pool(function, jobs, workers):
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(function, *job) for job in jobs]
        for i, f in enumerate(as_completed(futures), start=1):
            yield f.result()
            if i % 50 == 0 or i == len(jobs):
                print(f"{function.__name__}: {i}/{len(jobs)}", flush=True)


def frozen_trades():
    trades = pd.read_parquet(v2.HERE / "results_v2_632_5m.parquet")
    return trades[(trades.model == "M1-D") & (trades.entry_arm == CFG["entry_arm"])
                  & (trades.exit_arm == CFG["exit_arm"])].copy()


def check_parity(frame):
    orig = frame[frame["mode"] == "original"]
    parent = pd.read_parquet(v1.HERE / "all_opportunities.parquet")
    parent = parent[(parent.model == "M1-D") & (parent.entry_arm == "E1_edge")]
    old_fills = frozen_trades()
    for actual, expected, fields in (
        (orig[orig.eligible], parent, ["confirm_close_ms", "sweep_open_ms", "msb_price", "stop", "mid", "opp_target"]),
        (orig[orig.status == "fill"], old_fills, ["entry_ms", "entry", "stop", "risk"]),
    ):
        key = ["symbol", "week_key"]
        left = actual.set_index(key)[fields].sort_index()
        right = expected.set_index(key)[fields].sort_index()
        pd.testing.assert_frame_equal(left, right, check_dtype=False, check_exact=True)
    print(f"Parent parity: {len(parent)} opportunities, {len(old_fills)} entries", flush=True)


def prepare(manifest, workers):
    file = OUT / "structures_632.parquet"
    if file.exists():
        frame = pd.read_parquet(file)
    else:
        jobs = [(r.symbol, r.tick, r.dec) for r in manifest.itertuples()]
        frame = pd.DataFrame([v for batch in run_pool(derive, jobs, workers) for v in batch])
        frame["eligible"] = frame.eligible.eq(True)
        frame = frame.sort_values(["symbol", "week_key", "mode"]).reset_index(drop=True)
        atomic_frame(frame, file)
    check_parity(frame)
    return frame


def universe():
    manifest = pd.read_csv(SHARED / "universe_manifest.csv").query("pool == 'main632'").sort_values("symbol")
    if len(manifest) != 632 or manifest.symbol.nunique() != 632:
        raise ValueError("Universe drift")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=6)
    prepare(universe(), parser.parse_args().workers)
