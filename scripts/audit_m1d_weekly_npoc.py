"""Audit M1-D TPO labels and estimates against 5m history and native orders.

Run from repo root with .venv/bin/python -m scripts.audit_m1d_weekly_npoc.
This uses the original venue readers, a separate block-by-row TPO matrix,
and the raw native fills without the evaluator or precomputed paired means.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from yoyo.research_workspace import m1_touch as source

OUT = Path("experiments/active/exp-m1d-weekly-npoc-okx26-um632-20261214-v1/results")
U = 10**10
STEP = 300_000


@lru_cache(None)
def edges(week):
    monday = datetime.fromisoformat(week).replace(tzinfo=ZoneInfo("America/New_York"))
    return tuple(
        int(x.timestamp()) * 1000 for x in (monday - timedelta(days=7), monday)
    )


def center(low, high, unit):
    base = int(low.min())
    span = int(high.max()) - base
    if span < 80 * unit:
        return "narrow_prior"
    left = np.arange(80) * span
    bottom = (low.reshape(-1, 6).min(axis=1) - base) * 80
    top = (high.reshape(-1, 6).max(axis=1) - base) * 80
    overlap = (top[:, None] >= left) & (bottom[:, None] < left + span)
    overlap[:, -1] = top >= left[-1]
    votes = overlap.sum(0)
    winner = min(range(80), key=lambda i: (-votes[i], abs(i - 39.5), i))
    ticks, frac = divmod(base * 160 + span * (winner * 2 + 1), unit * 160)
    return (ticks + int(frac >= unit * 80)) * unit


def audit_symbol(venue, symbol, frame, tick):
    end = source.ms(source.CFG["end"][venue])
    ts, (_, h, l, c) = source.load_data(venue, symbol, end)
    hi, lo, close = (np.rint(x * U).astype(np.int64) for x in [h, l, c])
    profiles = {}
    for e in frame.itertuples():
        prior, start = edges(e.week)
        a, b, k = ts.searchsorted([prior, start, e.confirm_ms])
        assert (
            k - b == (e.confirm_ms - start) // STEP and ts[k - 1] + STEP == e.confirm_ms
        )
        assert abs(e.msb_close - c[k - 1]) < 1e-10
        mon = int(hi[b : b + 288].max())
        base = int(lo[b : b + 288].min())
        assert round(e.mon_low * U) == base and round(e.mon_high * U) == mon
        sw = b + (e.sweep_ms - start) // STEP
        peak = int(hi[sw : sw + 12].max())
        assert round(e.sweep_high * U) == peak > mon
        above = close[b + 288 : sw].reshape(-1, 12)[:, -1] > mon
        extended = 500 * (peak - mon) > 309 * (mon - base)
        assert e.review == (np.any(above[:-1] & above[1:]) and not extended)
        if start not in profiles:
            profiles[start] = (
                center(lo[a:b], hi[a:b], round(tick * U))
                if b - a == (start - prior) // STEP
                else "missing_prior"
            )
        p = profiles[start]
        if isinstance(p, str):
            assert pd.isna(e.poc) and e.state == p
            continue
        assert round(e.poc * U) == p
        covered = np.flatnonzero((lo[b:k] <= p) & (hi[b:k] >= p))
        expected = (
            "touched" if len(covered) else ("above" if p > close[k - 1] else "below")
        )
        assert e.state == expected
        if e.state == "below" and e.status == "fill":
            j = ts.searchsorted(e.entry_ms)
            assert e.hit_by_entry == np.any((lo[k:j] <= p) & (p <= hi[k:j]))


def audit_results(events, venue, summary):
    raw = pd.read_parquet(source.OUT / f"fills_{venue}.parquet").query("kind=='M1-D'")
    real = raw[raw.draw.eq(0)].set_index("ref")
    real["reference"] = raw[raw.draw.ne(0)].groupby("ref").net_r.mean()
    rows = events[events.status.eq("fill")].copy()
    rows["ref"] = rows.symbol + "/" + rows.confirm_ms.astype(str) + "/-1"
    assert sorted(rows.ref) == sorted(real.index)
    rows = rows.join(
        real[["net_r", "target", "entry", "reference"]], on="ref", validate="1:1"
    )
    selected = rows[rows.state.eq("below")]
    assert selected.at_or_below_tp.eq(selected.poc.le(selected.target)).all()
    assert selected.between_entry_tp.eq(
        selected.poc.gt(selected.target) & selected.poc.lt(selected.entry)
    ).all()
    for period, data in summary.items():
        sample = rows if period == "FULL" else rows[rows.split.eq(period)]
        for review, name in [(True, "outside_review"), (False, "standard")]:
            g = sample[sample.review.eq(review)]
            table = data[name]
            g = g[g.state.isin(["below", "above", "touched"])]
            paired = g[g.reference.notna()]
            expected = {}
            for key in ("all", "below", "other"):
                mask = g.state.eq("below")
                sub = g if key == "all" else g[mask if key == "below" else ~mask]
                pair = sub.dropna(subset=["reference"])
                r = table[key]
                assert r["n"] == len(sub) and r["matched"] == len(pair)
                expected[key] = (pair.net_r - pair.reference).mean()
                assert np.allclose(
                    [r["net_r"], r["control_r"], r["excess_r"]],
                    [sub.net_r.mean(), pair.reference.mean(), expected[key]],
                    atol=1e-12,
                    rtol=0,
                )
            delta = table["paired_below_minus_all"]
            assert (
                abs(expected["below"] - expected["all"] - delta["excess_delta"]) < 1e-12
            )
            if period == "OOS" and not review:
                # Same week draws, independent sum-and-denominator implementation.
                adj = paired.net_r - paired.reference
                chosen = adj.where(paired.state.eq("below"))
                agg = (
                    pd.concat([adj.rename("all"), chosen.rename("below")], axis=1)
                    .groupby(paired.week)
                    .agg(["sum", "count"])
                )
                n = len(agg)
                weights = np.random.default_rng(20261214).multinomial(
                    n, np.repeat(1 / n, n), 10000
                )
                total, num, sel, num_sel = [
                    (weights * col).sum(1) for col in agg.to_numpy().T
                ]
                valid = num_sel > 0
                low, high = np.percentile(
                    sel[valid] / num_sel[valid] - total[valid] / num[valid], [2.5, 97.5]
                )
                assert np.allclose(
                    [low, high],
                    [delta["excess_lo"], delta["excess_hi"]],
                    atol=1e-12,
                    rtol=0,
                )
    print(
        venue,
        len(events),
        "waves",
        len(rows),
        "fills",
        len(selected),
        "lower POCs including review",
        flush=True,
    )


def main():
    summary = json.loads((OUT / "summary.json").read_text())
    for venue, data in summary["venues"].items():
        events = pd.read_csv(
            OUT / f"events_{venue}.csv.gz", float_precision="round_trip"
        )
        ticks = (
            pd.read_csv(source.OUT / f"coverage_{venue}.csv").set_index("symbol").tick
        )
        audit_results(events, venue, data)
        for sym, g in events.groupby("symbol"):
            audit_symbol(venue, sym, g, ticks[sym])
        print(venue, "verified", flush=True)


if __name__ == "__main__":
    main()
