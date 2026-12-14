"""Reconcile ordinary-price controls from raw minutes and verify weekly weighting."""

import json
from pathlib import Path

import numpy as np
import pandas as pd


def main():
    root = Path(__file__).parent
    cfg = json.loads((root / "config.json").read_text())
    out = root / "results_okx_btc"
    events = pd.read_csv(out / "events.csv").set_index("week", verify_integrity=True)
    controls = pd.read_csv(out / "controls.csv.gz")
    stats = json.loads((out / "summary.json").read_text())["periods"]
    raw = pd.concat(
        [pd.read_csv(k["path"], usecols=["ts", "low", "high"]) for k in cfg["inputs"]]
    )
    raw.index = pd.to_datetime(raw.ts, unit="ms", utc=True).dt.tz_convert(
        cfg["timezone"]
    )
    bars = raw[["low", "high"]].mul(10).round().astype("int64")
    assert set(controls.week) == set(events.index[events.control_pairs > 0])
    for week, batch in controls.groupby("week"):
        event = events.loc[week]
        start = pd.Timestamp(week, tz=cfg["timezone"])
        previous = bars.loc[(start - pd.DateOffset(weeks=1)) : start].iloc[:-1]
        current = bars.loc[start : start + pd.DateOffset(weeks=1)].iloc[
            : int(event.observation_minutes)
        ]
        block = previous.resample("30min").agg({"low": "min", "high": "max"})
        lo, hi = block.low.min(), block.high.max()
        bins = np.minimum(79, ((block.to_numpy() - lo) * 80) // (hi - lo))
        rows = np.arange(80)
        hist = ((bins[:, :1] <= rows) & (rows <= bins[:, 1:])).sum(axis=0)
        offsets = batch.offset_ticks.to_numpy()
        ticks = (batch.price.to_numpy() * 10).round().astype(int)
        assert len(set(offsets)) == len(ticks) == 2 * event.control_pairs
        assert set(offsets) == set(-offsets)
        assert np.array_equal(ticks - round(event.poc * 10), offsets)
        assert np.max(abs(offsets)) * 5 <= abs(
            round(event.poc * 10) - round(event.open * 10)
        )
        assert ticks.min() >= lo and ticks.max() <= hi
        indices = np.minimum(79, (ticks - lo) * 80 // (hi - lo))
        assert (hist[indices] < hist.max()).all() and (hist[indices] > 0).all()
        lows, highs = current.to_numpy().T
        adverse = (
            round(event.open * 10) - (lows if event.side == 1 else highs)
        ) * event.side
        maxima = (
            np.maximum.accumulate(np.r_[0, adverse]) * 10000 / round(event.open * 10)
        )
        for row, tick in zip(batch.itertuples(), ticks):
            hits = np.flatnonzero((lows <= tick) & (highs >= tick))
            minute = int(hits[0]) if hits.size else -1
            assert minute == row.hit_min
            assert abs(row.pre_mae_bp - maxima[minute]) < 1e-7
            assert (
                abs(row.upper_mae_bp - maxima[minute + 1 if hits.size else -1]) < 1e-7
            )
    rates = controls.hit_min.ge(0).groupby(controls.week).mean()
    for name, summary in stats.items():
        e = events if name == "full" else events.loc[events.period == name]
        paired = e.join(rates.rename("rate"), how="inner")
        delta = paired.hit_min.ge(0).astype(float) - paired.rate
        assert len(paired) == summary["local"]["n"]
        assert abs(delta.mean() - summary["local"]["excess"]) < 1e-12
        assert abs(paired.rate.mean() - summary["local"]["control"]) < 1e-12
    unpaired = events.loc[events.control_pairs == 0]
    print(
        json.dumps(
            {
                "matched_weeks": len(rates),
                "verified_controls": len(controls),
                "unmatched_weeks": len(unpaired),
                "unmatched_hits": int((unpaired.hit_min >= 0).sum()),
                "unmatched_median_distance_bp": unpaired.distance_bp.median(),
                "matched_median_distance_bp": events.loc[
                    rates.index, "distance_bp"
                ].median(),
                "target_after_opposite": int(
                    ((events.race == "opposite") & (events.hit_min >= 0)).sum()
                ),
                "same_minute_as_open": int((events.hit_min == 0).sum()),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
