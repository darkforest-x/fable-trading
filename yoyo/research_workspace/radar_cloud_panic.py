"""Causal offline M3 cloud contacts and M4 panic retests on frozen OKX archives.

The simplified patterns measure independent fixed-horizon outcomes. They do not
reproduce the full Playbook state machine or place orders. All clocks are UTC.
Run build before fill and summarize with the commands in each configuration.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.research_workspace import m3_turnover as source

ROOT = Path(__file__).resolve().parents[2]
H = source.H
PARENT = source.OUT
OUTS = {
    "m3": ROOT / "experiments/active/exp-m3-cloud-contacts-okx-20261215-v1",
    "m4": ROOT / "experiments/active/exp-m4-panic-strength-okx-20261215-v1",
}
KEY = ["source", "symbol", "decision_ms"]
BEGIN = int(pd.Timestamp("2025-07-07", tz="UTC").timestamp() * 1000)
SPLIT = int(pd.Timestamp("2026-01-05", tz="UTC").timestamp() * 1000)
END = int(pd.Timestamp("2026-08-10", tz="UTC").timestamp() * 1000)
SEED = 20261215
RV_EDGES = (0.02, 0.04, 0.08, 0.16)


def dump(path, obj):
    source.dump(path, obj)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_panel():
    """Verify registered hourly fingerprints; preserve excluded names in the audit."""
    manifest = json.loads((PARENT / "inputs.json").read_text())
    frames, audit = {}, []
    for row in manifest:
        if row["source"] != "archive":
            continue
        if not row.get("bars") or row["gaps"]:
            audit.append({"symbol": row["symbol"], "excluded": "missing_or_gapped"})
            continue
        symbol = row["symbol"]
        bars, receipt = source.load("archive", symbol)
        if receipt != row or not bars.ts.diff().dropna().eq(H).all():
            raise ValueError(f"Archive changed or discontinuous: {symbol}")
        bars.index = pd.Index(bars.ts.to_numpy() + H, name="decision_ms")
        frames[symbol] = bars
        audit.append({"symbol": symbol, "digest": receipt["digest"], "bars": len(bars)})
    if source.BTC not in frames:
        raise ValueError("BTC archive unavailable")
    return frames, audit


def segment(t):
    if BEGIN <= t < SPLIT - 25 * H:
        return "early"
    if SPLIT <= t < END - 25 * H:
        return "late"
    return None


def rv_bucket(bars):
    """24 closed hourly log returns ending at the decision close."""
    rv = np.sqrt(np.log(bars.close).diff().pow(2).rolling(24).sum())
    return pd.Series(
        np.where(rv.isna(), -1, np.searchsorted(RV_EDGES, rv, side="right")),
        index=bars.index,
    )


def cloud_features(bars):
    """EMA20/50 and three-bar expansion, using completed 1h and UTC 4h bars."""
    c = bars.close
    fast, slow = (
        c.ewm(span=20, adjust=False).mean(),
        c.ewm(span=50, adjust=False).mean(),
    )
    groups = bars.ts.to_numpy() // (4 * H)
    four = bars.groupby(groups, sort=True).agg(
        close=("close", "last"), n=("ts", "size")
    )
    four = four[four.n.eq(4)].copy()
    four.index = (four.index + 1) * (4 * H)
    f4 = four.close.ewm(span=20, adjust=False).mean()
    s4 = four.close.ewm(span=50, adjust=False).mean()
    expand4 = (f4 > s4) & (f4 > f4.shift(3)) & ((f4 - s4) > (f4 - s4).shift(3))
    expand4 = (
        expand4.reindex(bars.index, method="ffill")
        .astype("boolean")
        .fillna(False)
        .astype(bool)
    )
    expand1 = (
        (fast > slow)
        & (fast > fast.shift(3))
        & ((fast - slow) > (fast - slow).shift(3))
    )
    return pd.DataFrame(
        {
            "fast": fast,
            "slow": slow,
            "expand": expand1 & expand4,
            "ceiling": bars.high.shift().rolling(24).max(),
        },
        index=bars.index,
    )


def contacts(bars):
    """Count separated cloud visits within one long trend, one rejection per visit."""
    f = cloud_features(bars)
    rows = []
    start = None
    in_touch = False
    emitted = False
    count = 0
    times = bars.index.to_numpy()
    opens, highs, lows, closes = (
        bars[k].to_numpy() for k in ("open", "high", "low", "close")
    )
    fast, slow, expanding, ceiling = (
        f[k].to_numpy() for k in ("fast", "slow", "expand", "ceiling")
    )
    for i, t in enumerate(times):
        if start is not None and (fast[i] <= slow[i] or closes[i] < slow[i]):
            start, in_touch, emitted, count = None, False, False, 0
        if start is None:
            if i >= 200 and expanding[i] and closes[i] > ceiling[i]:
                start = int(t)
            continue
        inside = lows[i] <= fast[i] and highs[i] >= slow[i]
        if inside and not in_touch:
            count += 1
            emitted = False
        if inside and not emitted and closes[i] > fast[i] and closes[i] > opens[i]:
            rows.append(
                {
                    "decision_ms": int(t),
                    "trend_start_ms": start,
                    "touch_count": count,
                    "group": str(count) if count < 3 else "3+",
                }
            )
            emitted = True
        in_touch = bool(inside)
    return rows


def pivot_lows(lows):
    """Strict 2/2 lows. The pivot becomes known two completed bars later."""
    lows = np.asarray(lows)
    if len(lows) < 5:
        return np.array([], dtype=int)
    m = np.isfinite(lows[2:-2])
    for other in (lows[:-4], lows[1:-3], lows[3:-1], lows[4:]):
        m &= lows[2:-2] < other
    return np.flatnonzero(m) + 2


def panic_episodes(times, btc_low, breadth):
    """First BTC 24h new low during majority decline, then a lower 2/2 low.

    Require a distinct nonoverlapping 5–24h pair. After an accepted pair, skip
    starts through its second confirmation. Breadth is measured at the first
    pivot close and only uses names with 24h returns available then.
    """
    pivots = pivot_lows(btc_low)
    rows, last = [], -1
    for a, b in zip(pivots[:-1], pivots[1:]):  # noqa: RUF007 -- Python 3.9
        if a <= last or a < 24 or not 5 <= b - a <= 24:
            continue
        if not np.isfinite(btc_low[a - 24 : b + 3]).all():
            continue
        if not (
            btc_low[a] < np.min(btc_low[a - 24 : a])
            and breadth[a] > 0.5
            and btc_low[b] < btc_low[a]
        ):
            continue
        rows.append(
            {
                "first_i": int(a),
                "second_i": int(b),
                "decision_ms": int(times[b + 2]),
                "breadth": float(breadth[a]),
                "btc_change": float(
                    btc_low[b - 2 : b + 3].min() / btc_low[a - 2 : a + 3].min() - 1
                ),
            }
        )
        last = b + 2
    return rows


def relative_groups(episode, lows, symbols):
    """Same BTC windows, higher coin low versus equal/lower, plus market rank."""
    a, b = episode["first_i"], episode["second_i"]
    left, right = lows[a - 2 : a + 3], lows[b - 2 : b + 3]
    valid = np.isfinite(left).all(axis=0) & np.isfinite(right).all(axis=0)
    ix = np.flatnonzero(valid)
    first = left[:, ix].min(axis=0)
    second = right[:, ix].min(axis=0)
    changes = second / first - 1
    ranks = pd.Series(changes).rank(method="average", pct=True).to_numpy()
    return [
        {
            "symbol": symbols[j],
            "group": "higher" if second[k] > first[k] else "not_higher",
            "coin_change": float(changes[k]),
            "btc_change": episode["btc_change"],
            "relative_btc": float(changes[k] - episode["btc_change"]),
            "market_percentile": float(ranks[k]),
        }
        for k, j in enumerate(ix)
    ]


def select_groups(rows, rng, maximum=5):
    """Uniformly sample each class per episode and retain inclusion probabilities."""
    result = [dict(r, selected=False, inclusion_probability=0.0) for r in rows]
    for group in ("higher", "not_higher"):
        ids = [i for i, r in enumerate(rows) if r["group"] == group]
        if not ids:
            continue
        k = min(maximum, len(ids))
        for i in ids:
            result[i]["inclusion_probability"] = k / len(ids)
        for i in rng.choice(ids, size=k, replace=False):
            result[int(i)]["selected"] = True
    return result


def controls(times, buckets, index, blocked, rng, begin, end):
    """Two same-coin controls, same split/UTC 6h/RV, within 30d and >25h."""
    t = times[index]
    valid = (
        (times >= begin)
        & (times < end - 25 * H)
        & (np.abs(times - t) > 25 * H)
        & (np.abs(times - t) <= 720 * H)
        & ((times // (6 * H)) % 4 == (t // (6 * H)) % 4)
        & (buckets == buckets[index])
        & (buckets >= 0)
        & ~blocked
    )
    # Require the whole next 25h, including the entry and exit bars.
    complete = np.zeros(len(times), dtype=bool)
    complete[:-25] = times[25:] - times[:-25] == 25 * H
    pool = np.flatnonzero(valid & complete)
    return rng.choice(pool, size=min(2, len(pool)), replace=False)


def build(study):
    out = OUTS[study]
    frames, audit = load_panel()
    rng = np.random.default_rng(SEED)
    events = []
    if study == "m3":
        for symbol, b in sorted(frames.items()):
            if symbol == source.BTC:
                continue
            for row in contacts(b):
                seg = segment(row["decision_ms"])
                if seg:
                    events.append(
                        dict(
                            row,
                            symbol=symbol,
                            source="archive",
                            segment=seg,
                            selected=True,
                            inclusion_probability=1.0,
                        )
                    )
    else:
        symbols = sorted(set(frames) - {source.BTC})
        times = np.arange(
            int(min(b.index.min() for b in frames.values())),
            int(max(b.index.max() for b in frames.values())) + H,
            H,
            dtype=np.int64,
        )
        closes = np.column_stack(
            [frames[s].close.reindex(times).to_numpy() for s in symbols]
        )
        lows = np.column_stack(
            [frames[s].low.reindex(times).to_numpy() for s in symbols]
        )
        returns = np.full_like(closes, np.nan)
        returns[24:] = closes[24:] / closes[:-24] - 1
        n = np.isfinite(returns).sum(axis=1)
        breadth = np.divide(
            (returns < 0).sum(axis=1),
            n,
            out=np.zeros(len(n), dtype=float),
            where=n >= 100,
        )
        btc_low = frames[source.BTC].low.reindex(times).to_numpy()
        for episode in panic_episodes(times, btc_low, breadth):
            seg = segment(episode["decision_ms"])
            if not seg:
                continue
            rows = relative_groups(episode, lows, symbols)
            for r in select_groups(rows, rng):
                events.append(
                    dict(
                        r,
                        source="archive",
                        segment=seg,
                        decision_ms=episode["decision_ms"],
                        first_ms=int(times[episode["first_i"]]),
                        second_ms=int(times[episode["second_i"]]),
                        breadth=episode["breadth"],
                    )
                )
    e = pd.DataFrame(events)
    if e.empty:
        raise ValueError("No events")
    e = e.sort_values(["decision_ms", "symbol"]).reset_index(drop=True)
    e.index.name = "event_id"
    paths = []
    for symbol, g in e.groupby("symbol", sort=True):
        b = frames[symbol]
        times = b.index.to_numpy()
        buckets = rv_bucket(b).to_numpy()
        blocked = np.isin(times, g.decision_ms)
        for event_id, row in g[g.selected].iterrows():
            i = int(times.searchsorted(row.decision_ms))
            if i >= len(times) or times[i] != row.decision_ms or buckets[i] < 0:
                continue
            begin, end = (BEGIN, SPLIT) if row.segment == "early" else (SPLIT, END)
            if i + 25 >= len(times) or times[i + 25] - times[i] != 25 * H:
                continue
            ctrl = controls(times, buckets, i, blocked, rng, begin, end)
            for slot, j in enumerate([i, *ctrl]):
                paths.append(
                    {
                        "event_id": int(event_id),
                        "draw": slot,
                        "source": "archive",
                        "symbol": symbol,
                        "decision_ms": int(times[j]),
                    }
                )
    e.to_parquet(out / "events.parquet")
    pd.DataFrame(paths).to_parquet(out / "paths.parquet", index=False)
    dump(
        out / "inputs.json",
        {"parent_manifest_sha256": sha(PARENT / "inputs.json"), "symbols": audit},
    )
    print(study, len(e), "events,", len(paths), "paths", flush=True)


def fill(study):
    """Replay selected clocks through the existing Nautilus adapter, with checkpoints."""
    from concurrent.futures import ProcessPoolExecutor, as_completed

    out = OUTS[study]
    paths = pd.read_parquet(out / "paths.parquet")
    saved = json.loads((out / "inputs.json").read_text())
    if saved["parent_manifest_sha256"] != sha(PARENT / "inputs.json"):
        raise ValueError("Parent manifest changed")
    meta = {r["symbol"]: r.get("digest") for r in saved["symbols"]}
    stamp = hashlib.sha256()
    for p in [
        out / "paths.parquet",
        out / "inputs.json",
        out / "config.json",
        Path(__file__),
        Path(source.__file__),
        Path(__file__).with_name("m3_turnover_fills.py"),
        ROOT / "yoyo/layers/l3_backtest/nautilus_independent.py",
    ]:
        stamp.update(p.read_bytes())
    folder = out / ("parts-" + stamp.hexdigest()[:16])
    folder.mkdir(exist_ok=True)
    jobs = [
        ("archive", sym, meta[sym], g.decision_ms.tolist(), folder)
        for sym, g in paths.groupby("symbol", sort=True)
    ]
    chunks = []
    with ProcessPoolExecutor(max_workers=3) as pool:
        futures = {pool.submit(source.execute_one, j): j[1] for j in jobs}
        for future in as_completed(futures):
            chunks.append(future.result())
            print(study, futures[future], len(chunks), "/", len(jobs), flush=True)
    fills = pd.concat(chunks, ignore_index=True)
    if len(fills) != len(paths[KEY].drop_duplicates()) or fills.duplicated(KEY).any():
        raise ValueError("Native fill coverage mismatch")
    fills = fills.sort_values(KEY).reset_index(drop=True)
    fills.to_parquet(out / "fills.parquet", index=False)
    for _, sym, *_ in jobs:
        (folder / f"archive_{sym}.parquet").unlink()
    folder.rmdir()


if __name__ == "__main__":
    action, study = sys.argv[1:3]
    if study not in OUTS:
        raise ValueError("Study must be m3 or m4")
    {"build": build, "fill": fill}[action](study)
