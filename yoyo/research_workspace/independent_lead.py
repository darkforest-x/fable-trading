"""Causal OKX local breakouts and a separate all-symbol launch census.

Reuses the frozen hourly sources, splits, fees and native entry/exit adapter
of exp-m3-turnover-okx-20261214-v1. Setup eligibility is clock-local. Future
fields and controls are attached only after fixing the complete alert tape.
Run with -m yoyo.research_workspace.independent_lead build, then fill.
"""

from __future__ import annotations

import hashlib
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.research_workspace import m3_turnover as parent

H = parent.H
OUT = parent.OUT.parent / "exp-independent-lead-okx-20261214-v1"
CFG = json.loads((OUT / "config.json").read_text())
SCORES = ("pre", "pulse", "relative")
KEY = ["source", "symbol", "decision_ms"]
METRICS = [
    "price",
    "day",
    "median_day",
    "breadth",
    "bucket",
    "ceiling",
    "six",
    "base",
    "short",
    "raw",
    "setup",
    "launch",
    *SCORES,
    *(k + "_count" for k in SCORES),
]
RNG = CFG["seed"]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pinned(source, manifest):
    """Load only the parent's gap-free hourly panels with their exact fingerprints."""
    bars = {}
    for row in manifest:
        if (
            row["source"] != source
            or not row.get("bars")
            or row["symbol"] == parent.BTC
        ):
            continue
        symbol = row["symbol"]
        b, info = parent.load(source, symbol)
        if info != row or info["gaps"] or not b.ts.diff().dropna().eq(H).all():
            raise ValueError(f"Hourly input changed or noncontiguous: {symbol}")
        b.index = pd.Index(b.ts + H, name="decision_ms")
        bars[symbol] = b
    return bars


def market(bars):
    """At each close use names with 24h history. No membership from future bars."""

    def clocks(b):
        prior = b.high.shift().rolling(6).max()
        return pd.DataFrame(
            {
                "day": b.close / b.close.shift(24) - 1,
                "three": b.close / b.close.shift(3) - 1,
                "short": b.close.gt(prior).astype(float),
            }
        ).iloc[24:]

    values = pd.concat([clocks(b) for b in bars.values()])
    groups = values.groupby(level=0)
    out = (
        groups[["day", "three"]]
        .median()
        .rename(columns={"day": "median_day", "three": "median_three"})
    )
    out["breadth"] = groups.short.mean()
    out["active"] = groups.size()
    return out.where(out.active.ge(100))


def trailing_count(s):
    """Number of prior 168 hours strictly below this value, excluding ties."""
    return s.rolling(169).rank(method="min") - 1


def refractory(raw):
    """Retain the first setup and suppress the next 24h even if its score failed."""
    out = np.zeros(len(raw), dtype=bool)
    last = -25
    for i in np.flatnonzero(raw):
        if i > last + 24:
            out[i] = True
            last = i
    return out


def decisions(b, market_frame):
    """All windows close at t or earlier. pre uses turnover t-3..t-1 divided
    by median t-27..t-4. pulse uses t / median t-24..t-1. relative subtracts
    market 3h return. Volatility uses 24 log changes through t. Both price
    ceilings exclude the current hour. No future eligibility or exit checks.
    """
    if not b.index.to_series().diff().dropna().eq(H).all():
        raise ValueError("Discontinuous close clock")
    c, h, v = b.close, b.high, b.turnover
    d = market_frame.reindex(c.index).copy()
    d["price"] = c
    d["day"] = c / c.shift(24) - 1
    d["ceiling"] = h.shift().rolling(24).max()
    d["six"] = h.shift().rolling(6).max()
    d["short"] = c > d.six
    rv = np.sqrt(np.log(c).diff().pow(2).rolling(24).sum())
    d["bucket"] = np.searchsorted(parent.CFG["rv_edges"], rv, side="right")
    med = v.shift().rolling(24).median()
    med = med.where(med.gt(0))
    d["pre"] = v.shift().rolling(3).mean() / med.shift(3)
    d["pulse"] = v / med
    d["relative"] = c / c.shift(3) - 1 - d.median_three
    valid = d.median_day.notna() & rv.notna()
    for k in SCORES:
        d[k + "_count"] = trailing_count(d[k])
        valid &= d[k + "_count"].notna()
    burst = (c > d.ceiling) & d.day.ge(0.1 - 1e-12) & d.median_day.le(0.02 + 1e-12)
    recent = burst.shift(fill_value=False).rolling(24, min_periods=1).max().eq(1)
    d["launch"] = burst & ~recent
    d["ready"] = valid
    d["base"] = (
        valid & ~recent & d.day.lt(0.05 - 1e-12) & d.breadth.le(0.10) & h.le(d.ceiling)
    )
    d["raw"] = d.base & d.short
    d["setup"] = refractory(d.raw)
    return d


def flagged(d, k):
    return d[k + "_count"].ge(152)


def forward(b, d, idx):
    """Attach only post-selection labels. Lead 1 means the next full close.
    Extrema are descriptive and never serve as simulated execution prices.
    """
    if len(idx) and (idx.max() + 25 >= len(d) or idx.min() < 0):
        raise ValueError("Incomplete label window")
    ix = idx[:, None] + np.arange(1, 25)
    c = b.close.to_numpy()
    initial = c[idx, None]
    high = b.high.to_numpy()[ix].max(axis=1) / initial.ravel() - 1
    low = b.low.to_numpy()[ix].min(axis=1) / initial.ravel() - 1
    launched = d.launch.to_numpy()[ix]
    if (launched.sum(axis=1) > 1).any():
        raise ValueError("Duplicate launch")
    lead = np.where(launched.any(axis=1), launched.argmax(axis=1) + 1, 0)
    gain = c[idx + lead] / initial.ravel() - 1
    above = c[ix] > d.ceiling.to_numpy()[idx, None]
    return {
        "lead": lead,
        "launch_gain": np.where(lead > 0, gain, np.nan),
        "target": (lead > 0) & (gain >= 0.05 - 1e-12),
        "break_lead": np.where(above.any(axis=1), above.argmax(axis=1) + 1, 0),
        "high_move": high,
        "low_move": low,
        "hit": high >= 0.10 - 1e-12,
        "adverse": low <= -0.05 + 1e-12,
    }


def matches(d, idx, valid, rng):
    """One same-coin calm non-breakout draw. No launch labels used in sampling."""
    t = d.index.to_numpy()
    block = (t // (6 * H)) % 4
    bucket = d.bucket.to_numpy()
    pool = np.flatnonzero(valid & (d.base & ~d.short).to_numpy())
    picked = []
    for i in idx:
        a, z = pool.searchsorted([i - 720, i + 721])
        j = pool[a:z]
        j = j[(np.abs(j - i) > 25) & (bucket[j] == bucket[i]) & (block[j] == block[i])]
        if len(j):
            picked.append((i, int(rng.choice(j))))
    return np.asarray(picked, dtype=int).reshape(-1, 2)


def census(d, begin, end):
    """Count independent closes before looking at any alert or score."""
    t = d.index.to_numpy()
    j = np.flatnonzero(d.launch & (t >= begin) & (t < end))
    sub = d.iloc[j][["price", "day", "median_day", "active"]].copy()
    sub["common"] = (t[j] >= begin + 24 * H) & (t[j] < end - 25 * H)
    if len(j) and j.min() < 24:
        raise ValueError("Launch without 24h history")
    before = j[:, None] - np.arange(1, 25)
    for key in ("short", "base", "raw", "setup"):
        sub["prior_" + key] = d[key].to_numpy()[before].any(axis=1)
    stages = {"ready": d.ready, "local": d.ready & d.short}
    stages["quiet"] = stages["local"] & d.breadth.le(0.10)
    stages["early"] = stages["quiet"] & d.day.lt(0.05 - 1e-12)
    for name, gate in stages.items():
        sub["stage_" + name] = gate.to_numpy()[before].any(axis=1)
    for name, on in [
        ("candidate", d.setup),
        *((k, d.setup & flagged(d, k)) for k in SCORES),
    ]:
        prior = on.to_numpy()[before]
        if (prior.sum(axis=1) > 1).any():
            raise ValueError("Overlapping setups")
        sub[name + "_lead"] = np.where(prior.any(axis=1), prior.argmax(axis=1) + 1, 0)
        sub[name + "_usable"] = (
            prior
            & (
                d.price.to_numpy()[j, None]
                >= d.price.to_numpy()[before] * (1.05 - 1e-12)
            )
        ).any(axis=1)
    return sub.reset_index()


def sample(b, d, begin, end, rng):
    t = d.index.to_numpy()
    valid = (t >= begin) & (t < end - 25 * H)
    i = np.flatnonzero(valid & d.setup.to_numpy())
    on = np.logical_or.reduce([flagged(d, k).to_numpy() for k in SCORES])
    # A truncated symbol must never rewrite its setup tape or promote a later pick.
    complete = np.arange(len(d)) + 25 < len(d)
    pair = matches(d, i[on[i] & complete[i]], valid & complete, rng)
    ix = np.r_[i, pair[:, 1]]
    a = d.iloc[ix][METRICS].copy()
    a["origin_ms"] = t[np.r_[i, pair[:, 0]]]
    a["control"] = np.arange(len(a)) >= len(i)
    a["complete"] = complete[ix]
    for k, v in forward(b, d, ix[complete[ix]]).items():
        a[k] = (
            pd.Series(v, index=np.flatnonzero(complete[ix]), dtype=float)
            .reindex(range(len(ix)))
            .to_numpy()
        )
    return a.reset_index()


def build():
    locked = json.loads((parent.OUT / "summary.json").read_text())
    for f, digest in locked["digests"].items():
        if sha(parent.OUT / f) != digest:
            raise ValueError(f"Parent changed {f}")
    manifest = json.loads((parent.OUT / "inputs.json").read_text())
    rng = np.random.default_rng(RNG)
    events, launches, inspect, counts = [], [], [], []
    for source, splits in parent.SPLITS.items():
        frames = pinned(source, manifest)
        m = market(frames)
        print(source, len(frames), "instruments", flush=True)
        for symbol, b in frames.items():
            d = decisions(b, m)
            for segment, begin, end in splits:
                tag = {"source": source, "symbol": symbol, "segment": segment}
                events.append(sample(b, d, begin, end, rng).assign(**tag))
                launches.append(census(d, begin, end).assign(**tag))
                period = d[(d.index >= begin) & (d.index < end - 25 * H)]
                counts.append(
                    dict(
                        **tag,
                        hours=len(period),
                        valid_market=int(period.breadth.notna().sum()),
                        complete_scores=int(period.ready.sum()),
                        raw=int(period.raw.sum()),
                        setups=int(period.setup.sum()),
                    )
                )
            if source == "quote" and symbol.split("-")[0] in parent.CASE:
                z = d.loc[
                    (d.index >= splits[-1][-1] - 24 * H) & (d.index <= parent.CASE_END),
                    METRICS,
                ]
                inspect.append(z.reset_index().assign(symbol=symbol))
    for chunk, name in [
        (events, "events"),
        (launches, "launches"),
        (inspect, "case_clocks"),
    ]:
        frame = pd.concat(chunk, ignore_index=True)
        print(name, len(frame))
        if name == "events":
            print(frame.groupby(["segment", "control"]).size())
        frame.to_parquet(OUT / (name + ".parquet"), index=False)
    pd.DataFrame(counts).to_csv(OUT / "coverage.csv", index=False)


def required(events):
    flags = np.logical_or.reduce([flagged(events, k) for k in SCORES])
    return events.loc[events.complete & (events.control | flags), KEY].drop_duplicates()


def fill():
    """Reuse every identical native clock. Resume only content-matched jobs."""
    events = pd.read_parquet(OUT / "events.parquet")
    clocks = required(events)
    old = pd.read_parquet(parent.OUT / "fills.parquet")
    if (
        sha(parent.OUT / "fills.parquet")
        != json.loads((parent.OUT / "summary.json").read_text())["digests"][
            "fills.parquet"
        ]
    ):
        raise ValueError("Unverified prior fills")
    replay(clocks, old, OUT, [])


def replay(clocks, old, out, extras):
    """Run only unseen symbol/clock pairs, verifying complete fills and source digests."""
    reuse = clocks.merge(old, on=KEY, validate="one_to_one")
    todo = clocks.merge(reuse[KEY], on=KEY, how="left", indicator=True)
    todo = todo[todo._merge == "left_only"]
    print("reuse", len(reuse), "new", len(todo), flush=True)
    root = Path(parent.__file__).resolve().parents[2]
    stamp = hashlib.sha256()
    for path in [
        *extras,
        out / "events.parquet",
        out / "config.json",
        parent.OUT / "inputs.json",
        Path(__file__),
        Path(parent.__file__),
        Path(__file__).with_name("m3_turnover_fills.py"),
        root / "yoyo/layers/l3_backtest/nautilus_independent.py",
    ]:
        stamp.update(path.read_bytes())
    folder = out / ("parts-" + stamp.hexdigest()[:16])
    folder.mkdir(exist_ok=True)
    meta = {
        (r["source"], r["symbol"]): r.get("digest")
        for r in json.loads((parent.OUT / "inputs.json").read_text())
    }
    jobs = [
        (s, k, meta[s, k], v.decision_ms.tolist(), folder)
        for (s, k), v in todo.groupby(["source", "symbol"])
    ]
    with ProcessPoolExecutor(max_workers=3) as pool:
        parts = list(pool.map(parent.execute_one, jobs))
    tape = pd.concat(
        [reuse.assign(reused=True)] + [x.assign(reused=False) for x in parts],
        ignore_index=True,
    )
    if len(tape) != len(clocks) or len(
        tape.merge(clocks, on=KEY, validate="one_to_one")
    ) != len(clocks):
        raise ValueError("Incomplete fills")
    tape.to_parquet(out / "fills.parquet", index=False)
    for s, k, *_ in jobs:
        (folder / f"{s}_{k}.parquet").unlink()
    folder.rmdir()
    print("native tape", len(tape))


if __name__ == "__main__":
    {"build": build, "fill": fill}[sys.argv[1]]()
