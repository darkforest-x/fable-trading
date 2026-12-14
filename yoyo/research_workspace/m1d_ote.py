"""Build four entry schedules on the frozen Swift V3 first short waves.

Input windows are complete NY-week MSB closes and their contiguous Binance
5m successors. A schedule is not a fill. Native matching consumes it later.
"""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "experiments/active"
OUT = BASE / "exp-playbook-m1d-ote-632-20261214-v1"
CFG = json.loads((OUT / "config.json").read_text())
SOURCE = BASE / CFG["source"]
WAVES = BASE / CFG["waves"]
START, CUT, END = CFG["clock"]
H, M5, Q = 3600000, 300000, 900000
N = 48


def tools():
    spec = importlib.util.spec_from_file_location(
        "shared_632", SOURCE / "lib_trendline.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def anchors(first, lows):
    """Pre-bar anchor, in ticks. Column j can use only MSB low and lows [:j]."""
    return np.minimum.accumulate(np.column_stack((first, lows)), axis=1)[:, :-1]


def order_level(base, peak, permille):
    """Short limit in integer ticks, rounded outward."""
    return base + ((peak - base) * permille + 999) // 1000


def rejections(bars, base, peak, edge, mid, stop):
    """First-touch zone and red closes using complete OHLC through each 15m close.

    An in-progress bar never supplies its own low anchor. Invalidations precede
    market entry. After a touch the first zone is held until rejection/expiry.
    """
    o, h, l, c = bars
    live = np.logical_and.accumulate((l > mid) & (h < stop), axis=1)
    red = live & (c < o)
    a = np.logical_or.accumulate(h >= edge, axis=1) & red & (c < edge)
    lower = order_level(base, peak, 620)
    upper = base + ((peak - base) * 790) // 1000
    hit = live & (h >= lower) & (l <= upper) & (lower <= upper)
    first = np.minimum.accumulate(
        np.where(hit, np.arange(h.shape[1]), h.shape[1]), axis=1
    )
    threshold = np.take_along_axis(lower, np.minimum(first, h.shape[1] - 1), axis=1)
    d = (first < h.shape[1]) & red & (c < threshold)
    return a, d, first


def streak(above):
    """Longest outside run in closed 1h bars from NY Tuesday until before sweep."""
    return int(np.diff(np.r_[-1, np.flatnonzero(~above), len(above)]).max() - 1)


def window(job):
    """Read the confirmed hour and post-MSB quarters, retaining all exclusion reasons."""
    group, tick, dec, lt = job
    sym = group.symbol.iat[0]
    with np.load(SOURCE / "data_1h" / f"{sym}.npz") as z:
        t, h, l, c = (z[k] for k in ("ts", "high", "low", "close"))
    with np.load(SOURCE / "data_5m" / f"{sym}.npz") as z:
        cm = z["ts"] + M5
        o5, h5, l5, c5 = lt.snap_ohlc_to_tick(
            *(z[k] for k in ("open", "high", "low", "close")), tick, dec
        )
    gaps = np.r_[np.flatnonzero(np.diff(cm) != M5), len(cm) - 1]
    records, quarters = [], []
    for r in group.itertuples():
        ms = r.confirm_close_ms
        lock, sw, k = t.searchsorted([r.mon_start + 24 * H, r.sweep_open_ms, ms - H])
        if not (
            t[k] + H == ms
            and t[sw] == r.sweep_open_ms
            and lock <= sw < k
            and np.isclose(h[sw], r.sweep_extreme, rtol=1e-12, atol=0)
            and np.isclose(c[k], r.confirm_close, rtol=1e-12, atol=0)
        ):
            raise ValueError((sym, r.i, "wave"))
        prior = streak(c[lock:sw] > r.mon_h)
        ext = r.sweep_extreme > r.mon_l + 1.618 * (r.mon_h - r.mon_l)
        edge = lt.align_tick(r.mon_h, tick, dec, "floor")
        mid = lt.align_tick((r.mon_h + r.mon_l) / 2, tick, dec, "ceil")
        opp = lt.align_tick(r.mon_l, tick, dec, "ceil")
        stop = lt.align_tick(r.sweep_extreme * 1.0015, tick, dec, "ceil")
        eps = tick * (1 - 1e-7)
        e = dict(
            event=r.i,
            symbol=sym,
            week_key=r.week_key,
            split="IS" if ms < CUT else "OOS",
            confirm_ms=ms,
            sweep_ms=r.sweep_open_ms,
            pivot_ms=r.msb_open_ms,
            msb_source=r.msb_source,
            peak=r.sweep_extreme,
            initial_low=l[k],
            mon_h=r.mon_h,
            prior=prior,
            extension=ext,
            review=not ext and prior >= 2,
            tick=tick,
            dec=dec,
            stop=stop,
            mid=mid,
            opp=opp,
            gate="geometry",
        )
        records.append(e)
        if (
            not 0.004 <= (stop - edge) / edge <= 0.12
            or min(edge - mid, edge - c[k], c[k] - mid, mid - opp) < eps
        ):
            continue
        e["gate"] = "missing_or_gap"
        j = cm.searchsorted(ms)
        if (
            j >= len(cm)
            or cm[j] != ms
            or ms % H
            or np.any(np.diff(t[lock : k + 1]) != H)
        ):
            continue
        cutoff = CUT if ms < CUT else END
        last = min(
            cm.searchsorted(min(r.expires_ms, cutoff), side="right") - 1,
            gaps[gaps.searchsorted(j)],
        )
        if last <= j + 1 or min(edge - c5[j], c5[j] - mid) < eps:
            continue
        end = int(cm[last])
        e.update(
            gate="eligible", end_ms=end, short_end=end < r.expires_ms, confirm_px=c5[j]
        )
        n = min(N, (last - j - 1) // 3)
        # Zero low ends the live mask permanently; no padded candle can trigger.
        q = np.zeros((4, N), dtype=np.int64)
        if n:
            sl = slice(j + 1, j + 1 + 3 * n)
            b = np.array(
                [
                    o5[sl][::3],
                    h5[sl].reshape(n, 3).max(1),
                    l5[sl].reshape(n, 3).min(1),
                    c5[sl][2::3],
                ]
            )
            q[:, :n] = np.rint(b / tick).astype(np.int64)
        quarters.append(q)
    return records, quarters


def build():
    import vectorbt as vbt

    if vbt.__version__ != "1.2.0":
        raise ValueError("VectorBT version drift")
    path = WAVES / "native_waves_632.parquet"
    digest = json.loads((WAVES / "provenance.json").read_text())["sha256"][
        str(path.relative_to(ROOT))
    ]
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError("Native wave archive changed")
    u = (
        pd.read_csv(SOURCE / "universe_manifest.csv")
        .query("pool=='main632'")
        .set_index("symbol")
    )
    w = pd.read_parquet(path)
    w = w[
        w.v3_kind.eq("M1-D") & w.confirm_close_ms.between(START, END, inclusive="left")
    ]
    if (
        len(u) != 632
        or set(u.index) != set(w.symbol)
        or w.duplicated(["symbol", "week_key"]).any()
        or not w.i.is_unique
    ):
        raise ValueError("Universe mismatch")
    lt = tools()
    jobs = [
        (g, float(u.at[s, "tick"]), int(u.at[s, "dec"]), lt)
        for s, g in w.groupby("symbol")
    ]
    records, arrays = [], []
    with ThreadPoolExecutor(5) as pool:
        for i, (rows, qs) in enumerate(pool.map(window, jobs), 1):
            records.extend(rows)
            arrays.extend(qs)
            if i % 100 == 0:
                print("read", i, len(records), flush=True)
    events = pd.DataFrame(records)
    events.to_parquet(OUT / "gates_632.parquet", index=False)
    f = events[events.gate == "eligible"].reset_index(drop=True).copy()
    f["end_ms"] = f.end_ms.astype("int64")
    bars = np.stack(arrays, axis=1)
    tick = f.tick.to_numpy()

    def ticks(k):
        return np.rint(f[k].to_numpy() / tick).astype("int64")[:, None]

    peak = ticks("peak")
    first = ticks("initial_low")[:, 0]
    base = anchors(first, bars[2])
    edge = np.ceil(f.mon_h.to_numpy() / tick - 1e-8).astype("int64")[:, None]
    a, d, hit = rejections(bars, base, peak, edge, ticks("mid"), ticks("stop"))
    for name, mask in [("A", a), ("D", d)]:
        chosen = pd.DataFrame(mask.T).vbt.signals.first().to_numpy().T
        offset = np.where(chosen.any(1), chosen.argmax(1), -1)
        if not np.array_equal(offset, np.where(mask.any(1), mask.argmax(1), -1)):
            raise ValueError("Signal routing changed")
        f[name] = offset
    f["touch"] = np.where(hit[:, -1] < N, hit[:, -1], -1)
    levels = (
        vbt.IndicatorFactory(
            input_names=["base", "peak"],
            param_names=["permille"],
            output_names=["value"],
        )
        .from_apply_func(order_level)
        .run(base, np.broadcast_to(peak, base.shape), [620, 705])
    )
    b, c = np.split(np.asarray(levels.value), 2, axis=1)
    # Rebuild every prefix independently. The current low cannot enter its own level.
    for j in range(N):
        prev = first if j == 0 else np.minimum(first, bars[2, :, :j].min(axis=1))
        np.testing.assert_array_equal(base[:, j], prev)
        for level, pct in [(b, 620), (c, 705)]:
            np.testing.assert_array_equal(
                level[:, j], order_level(prev, peak[:, 0], pct)
            )
    for k, arr in [("B", b), ("C", c)]:
        f[k] = list(arr)
    f["bases"] = list(base)
    f.to_parquet(OUT / "schedule_632.parquet", index=False)
    print(
        pd.crosstab(events.gate, events.review), len(f) * N, "prefix checks", flush=True
    )


if __name__ == "__main__":
    build()
