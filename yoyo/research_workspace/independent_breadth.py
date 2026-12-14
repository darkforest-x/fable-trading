"""Isolate participation at otherwise identical OKX local breakouts.

One exploratory same-coin broad clock per quiet setup where possible.
Inputs, labels, splits and independent fill policy come from independent_lead.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.research_workspace import independent_lead as lead
from yoyo.research_workspace.independent_lead import KEY, H, parent

OUT = lead.OUT.parent / "exp-independent-breadth-okx-20261214-v1"
CFG = json.loads((OUT / "config.json").read_text())


def broad_mask(d):
    """Use the same unscreened local trigger, replacing only the peer gate.
    Suppress hours after any qualifying launch with the original rolling clock.
    """
    burst = (
        (d.price > d.ceiling) & d.day.ge(0.10 - 1e-12) & d.median_day.le(0.02 + 1e-12)
    )
    recent = burst.shift(fill_value=False).rolling(24, min_periods=1).max().eq(1)
    return lead.refractory(
        d.ready
        & ~recent
        & d.day.lt(0.05 - 1e-12)
        & d.breadth.gt(0.10)
        & d.under_ceiling
        & d.short
    )


def draw(d, broad, begin, end, rng):
    """Use only pre-existing state and a complete horizon for matching."""
    t = d.index.to_numpy()
    valid = (t >= begin) & (t < end - 25 * H) & (np.arange(len(d)) + 25 < len(d))
    candidates = np.flatnonzero(valid & broad)
    quiet = np.flatnonzero(valid & d.setup)
    group = (
        (t // (6 * H)) % 4
        + 4 * d.bucket.to_numpy()
        + 32 * (d.day.to_numpy() >= 0)
        + 64 * (d.median_day.to_numpy() <= 0.02 + 1e-12)
    )
    pairs = []
    for i in quiet:
        a, z = candidates.searchsorted([i - 720, i + 721])
        j = candidates[a:z]
        j = j[(np.abs(j - i) > 25) & (group[j] == group[i])]
        if len(j):
            pairs.append((i, int(rng.choice(j))))
    return np.asarray(pairs, dtype=int).reshape(-1, 2), len(quiet), len(candidates)


def build():
    rng = np.random.default_rng(CFG["seed"])
    frames, counts = [], []
    manifest = json.loads((parent.OUT / "inputs.json").read_text())
    for source, splits in parent.SPLITS.items():
        bars = lead.pinned(source, manifest)
        m = lead.market(bars)
        for symbol, b in bars.items():
            d = lead.decisions(b, m)
            d["under_ceiling"] = b.high.le(d.ceiling)
            broad = broad_mask(d)
            for segment, begin, end in splits:
                pairs, n, k = draw(d, broad, begin, end, rng)
                counts.append(
                    {
                        "source": source,
                        "symbol": symbol,
                        "segment": segment,
                        "quiet": n,
                        "broad": k,
                        "matched": len(pairs),
                    }
                )
                if not len(pairs):
                    continue
                ix = pairs.ravel()
                frame = d.iloc[ix][
                    ["price", "day", "bucket", "breadth", "median_day", "setup"]
                ].copy()
                frame["origin_ms"] = np.repeat(d.index.to_numpy()[pairs[:, 0]], 2)
                frame["control"] = np.tile([False, True], len(pairs))
                for col, v in lead.forward(b, d, ix).items():
                    frame[col] = v
                frames.append(
                    frame.reset_index().assign(
                        source=source, symbol=symbol, segment=segment
                    )
                )
    rows = pd.concat(frames, ignore_index=True)
    old = pd.read_parquet(lead.OUT / "events.parquet")
    totals = pd.DataFrame(counts)
    if totals.quiet.sum() != (~old.control & old.complete).sum():
        raise ValueError("Changed original cohort")
    base = rows[~rows.control].merge(
        old[~old.control], on=KEY, validate="one_to_one", suffixes=("", "_old")
    )
    if len(base) * 2 != len(rows) or not base.target.eq(base.target_old).all():
        raise ValueError("Quiet clocks or outcomes changed")
    print(totals.groupby("segment")[["quiet", "broad", "matched"]].sum())
    totals.to_csv(OUT / "coverage.csv", index=False)
    rows.to_parquet(OUT / "events.parquet", index=False)


def fill():
    clocks = pd.read_parquet(OUT / "events.parquet")[KEY].drop_duplicates()
    old = pd.read_parquet(parent.OUT / "fills.parquet")
    first = pd.read_parquet(lead.OUT / "fills.parquet")
    known = pd.concat([old, first.drop(columns="reused")], ignore_index=True)
    if known.drop_duplicates().duplicated(KEY).any():
        raise ValueError("Conflicting prior native executions")
    lead.replay(
        clocks,
        known.drop_duplicates(KEY),
        OUT,
        [Path(__file__), lead.OUT / "fills.parquet"],
    )


if __name__ == "__main__":
    {"build": build, "fill": fill}[sys.argv[1]]()
