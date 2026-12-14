"""Reconstruct 24h side membership from native 5m history at V3 Deep closes.

Run from the repo root. Desktop Swift defines the two stages. The December
M1 adapter executes identical OHLC brackets for fills and matched controls.
Only the final inclusion mask changes, never the price, date or stop.
"""

from __future__ import annotations

import csv
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.research_workspace.m1d_body import sample_indices, volatility_bins
from yoyo.research_workspace.playbook_s1b_s2 import D, V, bracket

OUT = D.parent / "exp-m1-touch24-okx26-um632-20261214-v1"
CFG = json.loads((OUT / "config.json").read_text())
H, STEP = 3600000, 300000
DAY = 24 * H


def ms(date):
    return int(pd.Timestamp(date).timestamp() * 1000)


START, CUT = ms(CFG["start"]), ms(CFG["split"])


def weeks(end):
    """Calendar NY weeks. Never split a trade, Monday anchor or week at CUT."""
    m = pd.date_range("2020-03-02", "2026-12-14", tz="America/New_York", freq="W-MON")
    return [
        (ms(a), ms(b), str(a.date()))
        for a, b in zip(m, m[1:])  # noqa: RUF007 -- Python 3.9
        if ms(b) <= end and not ms(a) < CUT < ms(b)
    ]


def first_touches(ts, high, low, start):
    """Open time of the first closed 5m hit on each side through the supplied prefix."""
    if len(ts) < 288 or ts[0] != start or np.any(np.diff(ts) != STEP):
        raise ValueError("Incomplete Monday or gap")
    top, bottom = high[:288].max(), low[:288].min()
    d = 0.618 * (top - bottom)
    result = {}
    for side, hit in [(-1, high[288:] >= top + d), (1, low[288:] <= bottom - d)]:
        k = np.flatnonzero(hit)
        result[side] = int(ts[288 + k[0]]) if len(k) and d > 0 else -1
    return result


def visible(first, decision):
    return first >= 0 and decision - DAY <= first <= decision - STEP


def compile_detector():
    from yoyo.research_workspace import playbook_window

    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        playbook_window.build(work)
        src = (work / "Source.swift").read_bytes()
        (work / "main.swift").write_bytes(
            src + b"\n" + Path(__file__).with_suffix(".swift").read_bytes()
        )
        subprocess.run(
            ["swiftc", "-O", str(work / "main.swift"), "-o", str(OUT / "detector")],
            check=True,
        )
        (OUT / "detector_source.sha256").write_text(
            hashlib.sha256(src).hexdigest() + "\n"
        )


def quarters(ts, prices):
    """Complete 15m UTC candles only, never aggregate across a missing sub-bar."""
    o, h, l, c = prices
    i = np.flatnonzero((ts[:-2] % (3 * STEP) == 0) & (ts[2:] - ts[:-2] == 2 * STEP))
    return np.column_stack(
        [
            ts[i] / 1000,
            o[i],
            np.maximum.reduce([h[i], h[i + 1], h[i + 2]]),
            np.minimum.reduce([l[i], l[i + 1], l[i + 2]]),
            c[i + 2],
        ]
    ).astype("<f8")


def detect(ts, prices, blk, end):
    q = quarters(ts, prices)
    anchors, req, waves = {}, [], []
    counts = {"missing_open": 0, "missing_monday": 0, "truncated": 0, "eligible": 0}
    for start, stop, week in weeks(end):
        i = int(ts.searchsorted(start))
        if i == len(ts) or ts[i] != start:
            counts["missing_open"] += 1
            continue
        j = min(int(ts.searchsorted(stop)), int(blk.searchsorted(blk[i], side="right")))
        if j - i < 288:
            counts["missing_monday"] += 1
            continue
        counts["eligible"] += 1
        counts["truncated"] += int(ts[j - 1] + STEP < stop)
        if j - i < 300:
            continue
        warm = min(120, (i - int(blk.searchsorted(blk[i]))) // 12)
        begin = int(q[:, 0].searchsorted(start // 1000))
        req.append([begin - 4 * warm, begin, begin + (j - i) // 3, stop // 1000])
        anchors[start] = week, i, j, stop
    if not req:
        return waves, counts
    with tempfile.TemporaryDirectory() as temp:
        f = Path(temp) / "in"
        q.tofile(f.with_suffix(".bin"))
        f.with_suffix(".json").write_text(json.dumps(req))
        data = subprocess.check_output([str(OUT / "detector"), str(f)], text=True)
    for stamp, kind, sweep, confirm, sl, tp, anchor, when, px, status in csv.reader(
        data.splitlines()
    ):
        start, decision, confirm = (
            int(stamp) * 1000,
            int(when) * 1000,
            int(confirm) * 1000,
        )
        side = -1 if kind == "M1-D" else 1
        week, i, j, expiry = anchors[start]
        clock = decision or confirm
        k = int(ts.searchsorted(clock))
        if not (
            i < k <= j
            and ts[k - 1] + STEP == clock
            and clock >= confirm > int(sweep) * 1000
        ):
            raise ValueError("Invalid prefix")
        first = first_touches(ts[i:k], prices[1][i:k], prices[2][i:k], start)[side]
        waves.append(
            {
                "week": week,
                "split": "IS" if start < CUT else "OOS",
                "kind": kind,
                "side": side,
                "sweep_ms": int(sweep) * 1000,
                "confirm_ms": confirm,
                "entry_ms": decision,
                "signal_close": float(px),
                "raw_stop": float(sl),
                "raw_target": float(tp),
                "anchor": float(anchor),
                "first_ms": first,
                "on_list": visible(first, clock),
                "listed_at_msb": visible(first, confirm),
                "entry_i": k - 1,
                "end_i": j - 1,
                "expiry": expiry,
                "interrupted": ts[j - 1] + STEP < expiry,
                "status": status,
            }
        )
    return waves, counts


def inventory(venue):
    if venue == "okx26":
        from yoyo.research_workspace.m1_touch_okx import instruments

        return instruments()
    table = pd.read_csv(D / "universe_manifest.csv").query("pool == 'main632'")
    if len(table) != 632 or not table.symbol.is_unique:
        raise ValueError("Source pool changed")
    return {r.symbol: (float(r.tick), int(r.dec)) for r in table.itertuples()}


def load_data(venue, symbol, end):
    if venue == "okx26":
        from yoyo.research_workspace.m1_touch_okx import load

        return load(symbol, START - 7 * DAY, end)
    with np.load(D / "data_5m" / (symbol + ".npz")) as z:
        ts = z["ts"]
        a, b = ts.searchsorted([START - 7 * DAY, end])
        return ts[a:b], tuple(z[col][a:b] for col in ("open", "high", "low", "close"))


def prepare(waves, cm, close, tick, dec, align):
    """Freeze every entry before looking at outcomes. Both masks use this one list."""
    seen, actual = set(), []
    for r in waves:
        if r["status"] != "confirmed":
            continue
        i, side = r["entry_i"], r["side"]
        if i >= r["end_i"]:
            r["status"] = "no_horizon"
            continue
        entry = float(close[i])
        stop = align(r["raw_stop"], tick, dec, "floor" if side > 0 else "ceil")
        target = align(r["raw_target"], tick, dec, "ceil" if side > 0 else "floor")
        if r["entry_ms"] != cm[i] or abs(entry - r["signal_close"]) > tick * 0.501:
            raise ValueError("Entry timestamp or price mismatch")
        if min(side * (entry - stop), side * (target - entry), stop, target) <= 0:
            r["status"] = "tick_geometry"
            continue
        key = (i, side, stop, target, r["end_i"])
        if key in seen:
            r["status"] = "duplicate"
            continue
        seen.add(key)
        r.update(entry=entry, stop=stop, target=target, status="fill")
        actual.append(r)
    return actual


def execute(sym, venue, tick, dec, archive, months):
    from yoyo.research_workspace.run_m1d_body import lt, v2

    end = ms(CFG["end"][venue])
    ts, raw = load_data(venue, sym, end)
    if (
        np.any(np.diff(ts) <= 0)
        or np.any(ts % STEP)
        or any(not np.isfinite(x).all() or (x <= 0).any() for x in raw)
    ):
        raise ValueError(f"Invalid source: {sym}")
    block = np.r_[0, np.cumsum(np.diff(ts) != STEP)]
    waves, audit = detect(ts, raw, block, end)
    audit.update(
        symbol=sym,
        bars=len(ts),
        gaps=int(block[-1]),
        tick=tick,
        decimals=dec,
        first=int(ts[0]) if len(ts) else None,
        last=int(ts[-1]) if len(ts) else None,
    )
    for row in waves:
        row["symbol"] = sym
    if not waves:
        return audit, [], []
    cm = ts + STEP
    prices = lt.snap_ohlc_to_tick(*raw, tick, dec)
    close = prices[3]
    actual = prepare(waves, cm, close, tick, dec, lt.align_tick)
    blocked = np.zeros(len(ts), bool)
    for r in actual:
        a, b = cm.searchsorted([r["entry_ms"] - DAY, r["entry_ms"] + DAY + 1])
        blocked[a:b] = True
    vol = volatility_bins(close, cm, STEP, CFG["vol_edges"])
    native, results, rows = [], {}, []
    for r in actual:
        i, side = r["entry_i"], r["side"]
        horizon = r["end_i"] - i
        key = f"{sym}/{r['confirm_ms']}/{side}"
        seed = CFG["seed"] + int(hashlib.sha256(key.encode()).hexdigest()[:12], 16)
        picks = sample_indices(
            cm,
            block,
            vol,
            blocked,
            i,
            horizon,
            np.random.default_rng(seed),
            window=(START, CUT, end),
        )
        for n, j in enumerate([i, *picks]):
            price = float(close[j])
            sl, tp = r["stop"], r["target"]
            if n:
                sl, tp = bracket(
                    side, r["entry"], price, sl, tp, tick, dec, lt.align_tick
                )
            order = key + f"/{n}"
            old = (
                archive.get((int(cm[j]), price, side, sl, tp, int(cm[j + horizon])))
                if not n
                else None
            )
            rows.append(
                {
                    "ref": key,
                    "trade_id": order,
                    "draw": n,
                    "symbol": sym,
                    "kind": r["kind"],
                    "week": r["week"],
                    "split": r["split"],
                    "side": side,
                    "on_list": r["on_list"],
                    "interrupted": r["interrupted"],
                    "entry": price,
                    "entry_ms": cm[j],
                    "stop": sl,
                    "target": tp,
                    "end_ms": cm[j + horizon],
                    "vol_bin": vol[j],
                    "source": "parent" if old else "native",
                }
            )
            if old:
                results[order] = old
            else:
                native.append(
                    {
                        "trade_id": order,
                        "entry_i": j,
                        "end_i": j + horizon,
                        "block": block[j],
                        "side": side,
                        "entry": price,
                        "stop": sl,
                        "target_price": tp,
                        "risk": abs(price - sl),
                    }
                )
    if native:
        fills = v2._run_nautilus_market_legs(
            cm, *prices, block, pd.DataFrame(native), v2.STATIC_POLICY_OHLC, tick
        )
        if len(fills) != len(native) or not fills.trade_id.is_unique:
            raise ValueError(f"Native reconciliation: {sym}")
        results.update(fills.set_index("trade_id").to_dict("index"))
    path = D / "funding_index" / (sym + ".npz")
    ft = fr = np.array([])
    if venue == "um632" and path.exists():
        with np.load(path) as z:
            ft, fr = z["times"], z["rates"]
    for r in rows:
        f = results[r["trade_id"]]
        if (
            f["entry_ms"] != r["entry_ms"]
            or not r["entry_ms"] <= f["exit_ms"] <= r["end_ms"]
        ):
            raise ValueError("Native time")
        r.update(
            {
                k: f[k]
                for k in (
                    "gross_r",
                    "fee_r",
                    "net_r",
                    "exit_ms",
                    "exit_price",
                    "reason",
                    "ambiguous",
                )
            }
        )
        units = r["entry"] / abs(r["entry"] - r["stop"])
        cov, cost, _ = lt.compute_trade_real_funding_bp(
            int(r["entry_ms"]), int(r["exit_ms"]), r["side"], ft, fr, set(months)
        )
        r["fund_r"] = cost * units / 10000 if cov else np.nan
        r["stress_r"] = r["net_r"] - 0.001 * units * (1 + int(r["reason"] != 4))
    return audit, waves, rows


def frozen():
    """Index only equivalent native parent orders with unchanged weekly expiry."""
    t = pd.read_parquet(V / "results_v2_632_5m.parquet")
    t = t[t.entry_arm.eq("R15m_deep_reject_12h") & t.exit_arm.eq("T3_opp")]
    p = pd.read_parquet(
        V.parent
        / "exp-playbook-m1-swing-msb-sd-20261206-v1"
        / "all_opportunities.parquet"
    )
    keys = ["symbol", "side", "week_key", "confirm_close_ms"]
    x = t.merge(
        p[p.entry_arm.eq("E1_edge")][keys + ["opp_target", "expires_ms", "end_i5"]],
        on=keys,
        validate="1:1",
    )
    if len(t) != len(x):
        raise ValueError("Parent identity")
    lookup = {}
    for sym, g in x.groupby("symbol"):
        with np.load(D / "data_5m" / (sym + ".npz")) as z:
            ts = z["ts"]
        lookup[sym] = {
            (
                r["entry_ms"],
                r["entry"],
                r["side"],
                r["stop"],
                r["opp_target"],
                ts[r["end_i5"]] + STEP,
            ): r
            for r in g.to_dict("records")
        }
    return lookup


def batch(task):
    venue, sym, tick, dec, archive, months = task
    dest = OUT / "batches" / venue / (sym + ".json")
    if not dest.exists():
        audit, waves, rows = execute(sym, venue, tick, dec, archive, months)
        temp = dest.with_suffix(".partial")
        temp.write_text(json.dumps([audit, waves, rows], default=lambda v: v.item()))
        temp.replace(dest)
    return sym


def run(venue):
    from concurrent.futures import ProcessPoolExecutor, as_completed

    pool = inventory(venue)
    if len(pool) != {"okx26": 26, "um632": 632}[venue]:
        raise ValueError("Unexpected universe")
    dest = OUT / "batches" / venue
    dest.mkdir(parents=True, exist_ok=True)
    archive = frozen() if venue == "um632" else {}
    months = (
        json.loads((D / "funding_coverage.json").read_text())
        if venue == "um632"
        else {}
    )
    tasks = [
        (venue, s, *td, archive.get(s, {}), months.get(s, []))
        for s, td in sorted(pool.items())
    ]
    with ProcessPoolExecutor(max_workers=2 if venue == "okx26" else 5) as executor:
        jobs = {executor.submit(batch, t): t[1] for t in tasks}
        for i, job in enumerate(as_completed(jobs), 1):
            if job.exception():
                print("Failed", jobs[job], job.exception(), flush=True)
            if i % 25 == 0 or i == len(tasks):
                print(venue, i, len(tasks), flush=True)
        for job in jobs:
            job.result()
    audits, waves, fills = [], [], []
    for sym in sorted(pool):
        a, w, t = json.loads((dest / (sym + ".json")).read_text())
        audits.append(a)
        waves.extend(w)
        fills.extend(t)
    pd.DataFrame(audits).to_csv(OUT / f"coverage_{venue}.csv", index=False)
    pd.DataFrame(waves).to_parquet(OUT / f"waves_{venue}.parquet", index=False)
    pd.DataFrame(fills).to_parquet(OUT / f"fills_{venue}.parquet", index=False)


if __name__ == "__main__":
    if sys.argv[1] == "compile":
        compile_detector()
    else:
        run(sys.argv[1])
