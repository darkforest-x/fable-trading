"""Count distinct screen rows and conversion to native orders, without a P&L filter.

For this descriptive denominator only, restrict to complete observable NY weeks.
Missing future data never changes an entry or the main returns comparison.
"""

from __future__ import annotations

import sys

import pandas as pd

from yoyo.research_workspace.m1_touch import (
    CFG,
    CUT,
    OUT,
    STEP,
    first_touches,
    inventory,
    load_data,
    ms,
    weeks,
)


def observed_rows(symbol, ts, high, low, calendar):
    """One record per watchlist key on uninterrupted closed week paths."""
    for start, expiry, week in calendar:
        i, j = ts.searchsorted([start, expiry])
        if j - i != (expiry - start) // STEP:
            continue
        for side, first in first_touches(ts[i:j], high[i:j], low[i:j], start).items():
            if first != -1:
                yield {
                    "symbol": symbol,
                    "week": week,
                    "side": side,
                    "first_ms": first,
                    "split": "IS" if start < CUT else "OOS",
                }


def count(venue):
    end = ms(CFG["end"][venue])
    dates = weeks(end)
    rows = []
    for i, sym in enumerate(sorted(inventory(venue))):
        ts, (_, h, l, _) = load_data(venue, sym, end)
        rows.extend(observed_rows(sym, ts, h, l, dates))
        if (i + 1) % 100 == 0:
            print(venue, i + 1, flush=True)
    key = ["symbol", "week", "side", "first_ms", "split"]
    d = pd.DataFrame(rows)
    if d.duplicated(key[:-2]).any():
        raise ValueError("Duplicate first touch")
    d.to_parquet(OUT / f"touches_{venue}.parquet", index=False)


def reconcile(venue):
    key = ["symbol", "week", "side", "first_ms", "split"]
    d = pd.read_parquet(OUT / f"touches_{venue}.parquet")
    g = pd.read_parquet(OUT / f"waves_{venue}.parquet")
    g = g[~g.interrupted]
    orders = g[g.on_list & (g.status == "fill")]
    msb = g[g.listed_at_msb]
    for frame, col in [(orders, "orders"), (msb, "msb")]:
        counts = frame.groupby(key).size().reset_index(name=col)
        d = d.merge(counts, on=key, how="left", validate="1:1")
        d[col] = d[col].fillna(0).astype(int)
        if d[col].sum() != len(frame):
            raise ValueError("Differences between first touch and event prefix")
    data = []
    for split in ("IS", "OOS", "FULL"):
        sample = d if split == "FULL" else d[d.split == split]
        for side in (0, -1, 1):
            group = sample if side == 0 else sample[sample.side == side]
            data.append(
                {
                    "split": split,
                    "side": side,
                    "touch_rows": len(group),
                    "rows_with_msb": (group.msb > 0).sum(),
                    "rows_with_order": (group.orders > 0).sum(),
                    "pct": 100 * (group.orders > 0).mean(),
                    "orders": group.orders.sum(),
                }
            )
    result = pd.DataFrame(data)
    result.to_csv(OUT / f"conversion_{venue}.csv", index=False, float_format="%.6f")
    print(result.to_string(index=False))


if __name__ == "__main__":
    (count if sys.argv[1] == "count" else reconcile)(sys.argv[2])
