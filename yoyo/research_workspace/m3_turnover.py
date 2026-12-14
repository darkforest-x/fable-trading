"""Offline hourly M3-A ranking on OKX swaps, separate from display and production.

Inputs are registered 15m archives and the monitor's read-only OKX cache. Only
the first live M3-A condition per NY week is tested. A historical annotation
can use subsequent highs or be hidden by another pattern, so is not used.
Run the stages in config order: build, fill (Nautilus environment), summarize.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "experiments/active/exp-m3-turnover-okx-20261214-v1"
CFG = json.loads((OUT / "config.json").read_text())
CACHE = (
    Path.home()
    / "Library/Application Support/Fable/ImpulseMonitor/shared-candles/cache.sqlite3"
)
H = 3600000
NY = "America/New_York"
BTC = "BTC-USDT-SWAP"
KEYS = ["surge", "strength", "compact"]
COLS = ["ts", "open", "high", "low", "close", "turnover"]
CASE = [
    "EDEN",
    "TRUST",
    "RLS",
    "ENA",
    "OPG",
    "ACT",
    "AXIS",
    "KAT",
    "NMR",
    "INIT",
    "RIVER",
    "APR",
    "AUCTION",
    "SYRUP",
]


def ny(date):
    return int(pd.Timestamp(date, tz=NY).timestamp() * 1000)


SPLITS = {
    "archive": [
        ("early", ny(CFG["is_start"]), ny(CFG["split"])),
        ("validation", ny(CFG["split"]), ny(CFG["archive_end"])),
    ],
    "quote": [("recent", ny(CFG["recent_start"]), ny(CFG["recent_end"]))],
}
CASE_END = int(pd.Timestamp(CFG["case_end_utc"]).timestamp() * 1000)


def dump(path, obj):
    path.write_text(json.dumps(obj, indent=2, sort_keys=True, allow_nan=False) + "\n")


def checked(df, step):
    """Reject malformed input rather than interpolate or replace bars."""
    t = df.ts.to_numpy(dtype=np.int64)
    o, h, l, c, v = df[COLS[1:]].to_numpy(dtype=float).T
    if (
        not np.isfinite(df[COLS].to_numpy()).all()
        or (t % step).any()
        or (np.diff(t) <= 0).any()
        or (l <= 0).any()
        or (v < 0).any()
        or (np.minimum(o, c) < l).any()
        or (np.maximum(o, c) > h).any()
    ):
        raise ValueError("Unordered, duplicate, off-grid or invalid market rows")
    return df


def hourly(df):
    """Aggregate only complete UTC quarters. Proxy turnover is sum(volume * close)."""
    a = checked(df, H // 4)
    t = a.ts.to_numpy()
    i = np.flatnonzero((t[:-3] % H == 0) & (t[3:] - t[:-3] == 3 * H // 4))
    ix = i[:, None] + np.arange(4)
    return pd.DataFrame(
        {
            "ts": t[i],
            "open": a.open.to_numpy()[i],
            "high": a.high.to_numpy()[ix].max(axis=1),
            "low": a.low.to_numpy()[ix].min(axis=1),
            "close": a.close.to_numpy()[i + 3],
            "turnover": a.turnover.to_numpy()[ix].sum(axis=1),
        }
    )


def load(source, symbol):
    audit = {"source": source, "symbol": symbol}
    if source == "archive":
        files = list(
            (ROOT / "data/kline_fetched").glob(
                "okx_" + symbol.replace("-", "_") + "_15m_*.csv"
            )
        )
        if len(files) > 1:
            raise ValueError(f"Multiple inputs for {symbol}")
        if not files:
            return None, audit
        audit["input"] = files[0].name
        a = pd.read_csv(
            files[0], usecols=COLS[:-1] + ["volume"], float_precision="round_trip"
        )
        a["turnover"] = a.volume * a.close
        bars = hourly(a)
        audit["unaggregated_quarters"] = len(a) - len(bars) * 4
        bars = bars[bars.ts < ny(CFG["archive_end"])].reset_index(drop=True)
    else:
        key = "https://www.okx.com|" + symbol + "|1H"
        start = int(pd.Timestamp("2026-08-19T00:00:00Z").timestamp() * 1000)
        with closing(
            sqlite3.connect(CACHE.as_uri() + "?mode=ro", uri=True, timeout=15)
        ) as conn:
            raw = [
                json.loads(v)
                for (v,) in conn.execute(
                    "SELECT raw FROM candles WHERE key=? AND t>=? AND t<? ORDER BY t",
                    (key, start, CASE_END),
                )
            ]
        if not raw:
            return None, audit
        if not all(len(x) >= 9 and x[8] == "1" for x in raw):
            raise ValueError(f"Unconfirmed quote series: {symbol}")
        bars = pd.DataFrame(
            [[int(x[0]), *map(float, x[1:5]), float(x[7])] for x in raw], columns=COLS
        )
    if bars.empty:
        return None, audit
    checked(bars, H)
    audit.update(
        first_ms=int(bars.ts.iloc[0]),
        last_ms=int(bars.ts.iloc[-1]),
        bars=len(bars),
        gaps=int((bars.ts.diff() > H).sum()),
        zero_turnover=int((bars.turnover == 0).sum()),
        digest=hashlib.sha256(bars[COLS].to_numpy(dtype="<f8").tobytes()).hexdigest(),
    )
    return bars, audit


def features(b):
    """All features at t use bars closed by t, calculated within contiguous spans.

    EMA20/50 use close through t. Strength uses close[t]/close[t-24h] minus
    BTC's same return at the join. Surge divides quote value at t by the median
    over t-24h..t-1h, compression uses high and low over that same prior window.
    Volatility buckets use 24 hourly log returns ending at t.
    """
    c = b.close
    prior = b.turnover.shift().rolling(24).median()
    rv = np.sqrt(np.log(c).diff().pow(2).rolling(24).sum())
    f = pd.DataFrame(
        {
            "green": c.ewm(span=20, adjust=False).mean()
            >= c.ewm(span=50, adjust=False).mean(),
            "day": c / c.shift(24) - 1,
            "surge": b.turnover / prior.where(prior > 0),
            "compact": 1
            - b.high.shift().rolling(24).max() / b.low.shift().rolling(24).min(),
            "bucket": np.where(
                rv.isna(), -1, np.searchsorted(CFG["rv_edges"], rv, side="right")
            ),
        }
    )
    return f


def calendar(start, end):
    days = pd.date_range(
        pd.Timestamp(start, unit="ms", tz="UTC").tz_convert(NY),
        pd.Timestamp(end, unit="ms", tz="UTC").tz_convert(NY),
        freq="W-MON",
        inclusive="left",
    )
    for d in days:
        yield (
            int(d.timestamp() * 1000),
            int((d + pd.DateOffset(days=7)).timestamp() * 1000),
        )


def first_break(b, f, start, end):
    """First green 1h close above the locked Monday high on the gap-free prefix."""
    t = b.ts.to_numpy()
    a, r, z = t.searchsorted([start, start + 24 * H, end])
    if a < 200 or r >= z or t[a - 200] != start - 200 * H or t[r] != start + 24 * H:
        return None
    hi = b.high.iloc[a:r].max()
    lo = b.low.iloc[a:r].min()
    if hi / lo - 1 < 0.004:
        return None
    hits = np.flatnonzero((b.close.to_numpy()[r:z] > hi) & f.green.to_numpy()[r:z])
    if not len(hits):
        return None
    i = r + int(hits[0])
    return i if t[i] == start + (i - a) * H else None


def candidates(symbol, b, btc_day, source):
    """Rank inputs only. No condition on subsequent prices or bar availability."""
    block = b.ts.diff().ne(H).cumsum()
    f = pd.concat([features(x) for _, x in b.groupby(block, sort=False)])
    rows = []
    for segment, begin, finish in SPLITS[source] + (
        [("case", ny(CFG["recent_end"]), CASE_END)] if source == "quote" else []
    ):
        for week, expire in calendar(begin, finish):
            i = first_break(b, f, week, min(expire, finish))
            if i is None:
                continue
            t = int(b.ts.iat[i]) + H
            ref = btc_day.get(t, np.nan)
            day = float(f.day.iat[i])
            row = {
                "symbol": symbol,
                "source": source,
                "segment": segment,
                "week_ms": week,
                "decision_ms": t,
                "price": float(b.close.iat[i]),
                "bucket": int(f.bucket.iat[i]),
                "day": day,
                "surge": float(f.surge.iat[i]),
                "strength": day - ref,
                "compact": float(f.compact.iat[i]),
            }
            row["reason"] = (
                "boundary"
                if segment != "case" and t + 25 * H >= finish
                else "missing_feature"
                if not np.isfinite([row[k] for k in KEYS]).all()
                else "already_up"
                if day >= 0.10 - 1e-12
                else "eligible"
            )
            rows.append(row)
    return rows, f


def ranks(events):
    """Freeze every hour's membership, tie break and order before attaching labels."""
    a = events[events.reason == "eligible"].copy()
    a["n"] = a.groupby("decision_ms").symbol.transform("size")
    a["k"] = (a.n + 9) // 10
    for key in KEYS:
        order = a.sort_values([key, "symbol"], ascending=[False, True])
        a[key + "_rank"] = order.groupby("decision_ms").cumcount() + 1
    return a


def complete(t):
    mask = np.zeros(len(t), bool)
    mask[:-25] = t[25:] - t[:-25] == 25 * H
    return mask


def draw(t, buckets, valid, blocked, i, begin, end, rng):
    """Same symbol and split, UTC six-hour bin, past RV bucket, within 30 days."""
    a, z = t.searchsorted(
        [max(begin, t[i] - 720 * H), min(end - 25 * H, t[i] + 721 * H)]
    )
    j = np.arange(a, z)
    ok = (
        valid[j]
        & ~blocked[j]
        & (buckets[j] == buckets[i])
        & (np.abs(t[j] - t[i]) > 25 * H)
        & ((t[j] // (6 * H)) % 4 == (t[i] // (6 * H)) % 4)
    )
    pool = j[ok]
    return rng.choice(pool, size=min(len(pool), 2), replace=False)


def label(b, i):
    """Independent forward extrema, never interpreted as fills or intrabar order."""
    ref = b.close.iat[i]
    up = b.high.to_numpy()[i + 1 : i + 25] / ref - 1
    down = b.low.to_numpy()[i + 1 : i + 25] / ref - 1
    pos = np.flatnonzero(up >= 0.10 - 1e-12)
    neg = np.flatnonzero(down <= -0.05 + 1e-12)
    return {
        "hit": int(len(pos) > 0),
        "adverse": int(len(neg) > 0),
        "both": int(bool(len(pos) and len(neg))),
        "lead_hours": int(pos[0]) + 1 if len(pos) else None,
        "high_move": float(up.max()),
        "low_move": float(down.min()),
    }


def build():
    roster = (OUT / "universe.txt").read_text().splitlines()
    data = {}
    audit = []
    allrows = []
    for source in SPLITS:
        btc, meta = load(source, BTC)
        audit.append(meta)
        returns = btc.set_index("ts").close.pct_change(24, fill_method=None)
        returns[btc.ts.diff(24).to_numpy() != 24 * H] = np.nan
        btc_day = dict(zip(btc.ts + H, returns))
        for sym in roster:
            if sym == BTC:
                continue
            b, meta = load(source, sym)
            audit.append(meta)
            if b is None:
                continue
            rows, f = candidates(sym, b, btc_day, source)
            allrows.extend(rows)
            if rows:
                data[(source, sym)] = (b, f.bucket.to_numpy())
    events = pd.DataFrame(allrows)
    a = ranks(events)
    events = events.join(a[["n", "k"] + [k + "_rank" for k in KEYS]])
    details = []
    rng = np.random.default_rng(CFG["seed"])
    bounds = {seg: (lo, hi) for src in SPLITS.values() for seg, lo, hi in src}
    for key, g in events.groupby(["source", "symbol"], sort=True):
        b, buckets = data[key]
        t = b.ts.to_numpy() + H
        valid = complete(t)
        blocked = np.isin(t, g.decision_ms)
        for idx, r in g.iterrows():
            if r.segment == "case" or r.reason != "eligible":
                continue
            i = t.searchsorted(r.decision_ms)
            if not valid[i]:
                continue
            ctrl = draw(t, buckets, valid, blocked, i, *bounds[r.segment], rng)
            for slot, j in enumerate([i, *ctrl]):
                details.append(
                    dict(
                        event_id=idx,
                        draw=slot,
                        symbol=r.symbol,
                        source=r.source,
                        decision_ms=t[j],
                        **label(b, j),
                    )
                )
    events.index.name = "event_id"
    events.to_parquet(OUT / "events.parquet")
    pd.DataFrame(details).to_parquet(OUT / "paths.parquet", index=False)
    dump(OUT / "inputs.json", audit)
    print(events.groupby(["segment", "reason"]).size())
    print(len(details), "paths")


def execute_one(payload):
    from yoyo.research_workspace.m3_turnover_fills import execute

    src, sym, digest, times, folder = payload
    part = folder / f"{src}_{sym}.parquet"
    if part.exists():
        return pd.read_parquet(part)
    b, meta = load(src, sym)
    if digest != meta.get("digest"):
        raise ValueError(f"Source changed for {sym}")
    trades = execute(sym, b, sorted(set(times)))
    if sorted(trades.decision_ms) != sorted(set(times)):
        raise ValueError(f"Incomplete fills: {sym}")
    trades["source"] = src
    trades["symbol"] = sym
    temp = part.with_suffix(".tmp")
    trades.to_parquet(temp, index=False)
    temp.replace(part)
    return trades


def fill():
    # Keep completed native jobs on interrupt. Changes in data or code
    # invalidate checkpoints, never mixing different runs in one result.
    stamp = hashlib.sha256()
    for file in [
        OUT / "paths.parquet",
        OUT / "inputs.json",
        OUT / "config.json",
        Path(__file__),
        Path(__file__).with_name("m3_turnover_fills.py"),
        ROOT / "yoyo/layers/l3_backtest/nautilus_independent.py",
    ]:
        stamp.update(file.read_bytes())
    folder = OUT / ("parts-" + stamp.hexdigest()[:16])
    folder.mkdir(exist_ok=True)
    manifest = {
        (x["source"], x["symbol"]): x.get("digest")
        for x in json.loads((OUT / "inputs.json").read_text())
    }
    jobs = [
        (s, k, manifest[s, k], v.decision_ms.tolist(), folder)
        for (s, k), v in pd.read_parquet(OUT / "paths.parquet").groupby(
            ["source", "symbol"]
        )
    ]
    with ProcessPoolExecutor(max_workers=3) as pool:
        frames = list(pool.map(execute_one, jobs))
    trades = pd.concat(frames, ignore_index=True)
    trades.to_parquet(OUT / "fills.parquet", index=False)
    print(len(trades), "unique native trades")
    for s, k, *_ in jobs:
        (folder / f"{s}_{k}.parquet").unlink()
    folder.rmdir()


if __name__ == "__main__":
    {"build": build, "fill": fill}[sys.argv[1]]()
