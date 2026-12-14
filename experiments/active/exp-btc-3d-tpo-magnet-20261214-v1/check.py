"""Independently audit three-day TPO events and summaries against raw minutes."""

import json
from pathlib import Path

import numpy as np
import pandas as pd


def close(actual, expected, tol=1e-9):
    assert abs(float(actual) - float(expected)) <= tol, (actual, expected)


def read_raw(cfg):
    parts = []
    for item in cfg["inputs"]:
        path = Path(item["path"])
        assert path.stat().st_size == item["bytes"]
        parts.append(pd.read_csv(path, usecols=["ts", "open", "high", "low", "close"]))
    raw = pd.concat(parts, ignore_index=True)
    ts = raw.ts.to_numpy()
    assert (np.diff(ts) > 0).all() and (ts % 60_000 == 0).all()
    values = raw[["open", "high", "low", "close"]].to_numpy() / cfg["tick"]
    rounded = np.rint(values)
    assert np.isfinite(values).all() and np.max(np.abs(values - rounded)) <= 1e-6
    ticks = rounded.astype(np.int64)
    assert (ticks[:, 0] <= ticks[:, 1]).all() and (ticks[:, 2] <= ticks[:, 3]).all()
    assert (ticks[:, 1] >= ticks[:, [0, 2, 3]].max(axis=1)).all()
    assert (ticks[:, 2] <= ticks[:, [0, 1, 3]].min(axis=1)).all()
    index = pd.to_datetime(ts, unit="ms", utc=True).tz_convert(cfg["timezone"])
    return pd.DataFrame(ticks, index=index, columns=["open", "high", "low", "close"])


def positions(bars, start, end):
    index = bars.index
    left, right = index.searchsorted(start), index.searchsorted(end)
    expected = (end.tz_convert("UTC") - start.tz_convert("UTC")).total_seconds() / 60
    assert right - left == int(expected)
    return bars.iloc[left:right]


def profile(prior, cfg):
    block = cfg["minutes_per_block"]
    assert len(prior) % block == 0
    low, high = int(prior.low.min()), int(prior.high.max())
    assert high > low
    block_low = prior.low.to_numpy().reshape(-1, block).min(axis=1)
    block_high = prior.high.to_numpy().reshape(-1, block).max(axis=1)
    rows = cfg["rows"]
    span = high - low
    edges = np.arange(rows + 1, dtype=np.int64)
    row_low = low + (edges[:-1] * span + rows - 1) // rows
    row_high = low + (edges[1:] * span + rows - 1) // rows - 1
    row_high[-1] = high
    counts = (
        (block_low[:, None] <= row_high[None, :])
        & (block_high[:, None] >= row_low[None, :])
    ).sum(axis=0)
    peak = counts.max()
    tied = np.flatnonzero(counts == peak)
    row = min(tied, key=lambda value: (abs(2 * value + 1 - rows), value))
    price = low + ((2 * row + 1) * (high - low) + rows) // (2 * rows)
    return low, high, counts, int(row), int(price)


def row_of(price, low, high, rows):
    return np.minimum((price - low) * rows // (high - low), rows - 1)


def first_hit(high, low, target):
    touched = (low <= target) & (high >= target)
    return int(touched.argmax()) if touched.any() else -1


def path(high, low, mark, target):
    hit = first_hit(high, low, target)
    side = int(np.sign(target - mark))
    if not side:
        return {"hit_min": hit, "pre_mae_bp": 0.0, "upper_mae_bp": 0.0}
    adverse = mark - low if side > 0 else high - mark
    stop = len(high) if hit < 0 else hit
    before = int(adverse[:stop].max(initial=0))
    through = max(before, int(adverse[hit])) if hit >= 0 else before
    return {
        "hit_min": hit,
        "pre_mae_bp": 10000 * before / mark,
        "upper_mae_bp": 10000 * through / mark,
    }


def race(first, other):
    if first == other:
        return "neither" if first < 0 else "ambiguous"
    return "poc" if other < 0 or 0 <= first < other else "opposite"


def expected_calendar(bars, cfg):
    """Rebuild included and excluded windows directly from raw timestamps."""
    zone = cfg["timezone"]
    sample_start, cut, sample_end = [
        pd.Timestamp(cfg[key]).tz_convert(zone) for key in ("start", "split", "end")
    ]
    anchor = pd.Timestamp(cfg["anchor_local"]).tz_localize(zone)
    step = pd.DateOffset(days=3)
    dates = [anchor - step]
    while dates[-1] + step <= sample_end:
        dates.append(dates[-1] + step)
    included, excluded = [], []

    def complete(left, right):
        first = bars.index.searchsorted(left)
        last = bars.index.searchsorted(right)
        expected = int((right.tz_convert("UTC") - left.tz_convert("UTC")).total_seconds() // 60)
        return last - first == expected

    for index in range(1, len(dates) - 1):
        left, right = dates[index], dates[index + 1]
        if left < sample_start or right > sample_end:
            continue
        reasons = []
        if not complete(dates[index - 1], left):
            reasons.append("profile_gap")
        if not complete(left, right):
            reasons.append("observation_gap")
        if left < cut < right:
            reasons.append("split")
        week = left.date().isoformat()
        if reasons:
            excluded.append({"week": week, "reason": "+".join(reasons)})
        else:
            included.append((week, "early" if right <= cut else "late"))
    return included, excluded


def check_event(event, bars, cfg):
    zone = cfg["timezone"]
    start = pd.Timestamp(event.week).tz_localize(zone)
    previous = start - pd.DateOffset(days=3)
    end = start + pd.DateOffset(days=3)
    prior = positions(bars, previous, start)
    future = positions(bars, start, end)
    low, high, counts, row, poc = profile(prior, cfg)
    mark = int(future.open.iloc[0])

    for key, actual, expected in (
        ("open", event.open, mark * cfg["tick"]),
        ("poc", event.poc, poc * cfg["tick"]),
        ("prior_low", event.prior_low, low * cfg["tick"]),
        ("prior_high", event.prior_high, high * cfg["tick"]),
    ):
        close(actual, expected)
    assert int(event.row) == row
    assert int(event.row_count) == int(counts[row])
    assert int(event.peak_ties) == int((counts == counts[row]).sum())
    assert int(event.profile_blocks) == len(prior) // cfg["minutes_per_block"]
    assert int(event.observation_minutes) == len(future)

    values = path(future.high.to_numpy(), future.low.to_numpy(), mark, poc)
    opposite = first_hit(future.high.to_numpy(), future.low.to_numpy(), 2 * mark - poc)
    assert int(event.side) == int(np.sign(poc - mark))
    assert int(event.mid_side) == int(np.sign(low + high - 2 * mark))
    assert int(event.opposite_min) == opposite
    assert event.race == (race(values["hit_min"], opposite) if mark != poc else "at_open")
    for key, expected in values.items():
        close(getattr(event, key), expected)
    close(event.distance_bp, 10000 * abs(poc - mark) / mark)
    return low, high, counts, row, poc, mark, future


def check_controls(event, batch, details, cfg):
    low, high, counts, _, poc, mark, future = details
    offsets = batch.offset_ticks.to_numpy(dtype=np.int64)
    assert len(batch) == 2 * int(event.control_pairs)
    assert len(set(offsets)) == len(offsets)
    assert len({abs(value) for value in offsets}) == int(event.control_pairs)
    assert set(offsets) == {-int(value) for value in offsets}
    max_distance = min(
        abs(mark - poc) * cfg["distance_band_pct"] // 100,
        poc - low,
        high - poc,
    )
    targets = poc + offsets
    assert (np.abs(offsets) <= max_distance).all()
    assert (targets >= low).all() and (targets <= high).all()
    target_rows = row_of(targets, low, high, cfg["rows"])
    assert (counts[target_rows] > 0).all() and (counts[target_rows] < counts.max()).all()
    by_offset = batch.set_index("offset_ticks", verify_integrity=True)
    for offset, target in zip(offsets, targets):
        control = by_offset.loc[int(offset)]
        close(control.price, int(target) * cfg["tick"])
        labels = path(future.high.to_numpy(), future.low.to_numpy(), mark, int(target))
        for key, expected in labels.items():
            close(getattr(control, key), expected)


def local_contrast(events, controls, cfg):
    if controls.empty:
        return {"n": 0}
    control_hits = controls.assign(touched=controls.hit_min.ge(0).astype(float))
    rates = control_hits.groupby("week").touched.mean()
    matched = events[events.week.isin(rates.index)]
    actual = matched.hit_min.ge(0).to_numpy(dtype=float)
    control = matched.week.map(rates).to_numpy(dtype=float)
    diff = actual - control
    groups = (pd.to_datetime(matched.week) - pd.Timestamp("2021-10-18")).dt.days.to_numpy() // 28
    unique, inverse = np.unique(groups, return_inverse=True)
    totals = np.bincount(inverse, weights=diff)
    sizes = np.bincount(inverse)
    rng = np.random.default_rng(cfg["seed"])
    draws = rng.integers(len(unique), size=(cfg["bootstrap"]["draws"], len(unique)))
    means = totals[draws].sum(1) / sizes[draws].sum(1)
    tail = (1 - cfg["bootstrap"]["confidence"]) / 2
    center = float(diff.mean())
    return {
        "n": len(diff),
        "actual": float(actual.mean()),
        "control": float(control.mean()),
        "excess": center,
        "ci": np.quantile(means, [tail, 1 - tail]).tolist(),
        "centered_p": float(
            (1 + np.count_nonzero(np.abs(means - center) >= abs(center) - 1e-12))
            / (len(means) + 1)
        ) if np.ptp(means) > 1e-12 else None,
        "groups": len(unique),
        "nonzero_groups": int((np.abs(totals) > 1e-12).sum()),
        "better": int((diff > 0).sum()),
        "worse": int((diff < 0).sum()),
    }


def check_summary(events, controls, summary, cfg):
    expected_decision = "inconclusive"
    for name in ("early", "late", "full"):
        event_part = events if name == "full" else events[events.period == name]
        control_part = controls if name == "full" else controls[controls.period == name]
        recorded = summary["periods"][name]
        assert recorded["weeks"] == len(event_part)
        assert recorded["hits"] == int(event_part.hit_min.ge(0).sum())
        assert recorded["random_levels"] == len(control_part)
        contrast = local_contrast(event_part, control_part, cfg)
        for key, value in contrast.items():
            expected = recorded["local"][key]
            if isinstance(value, list):
                np.testing.assert_allclose(expected, value, atol=1e-12, rtol=0)
            elif value is None:
                assert expected is None
            elif isinstance(value, float):
                close(expected, value, 1e-12)
            else:
                assert expected == value
    early, late = [summary["periods"][name]["local"] for name in ("early", "late")]
    if all(item["ci"][0] > 0 and item["nonzero_groups"] >= 10 for item in (early, late)):
        expected_decision = "promising_historical_only"
    elif all(item["ci"][1] < 0 for item in (early, late)):
        expected_decision = "rejected"
    assert summary["decision"] == expected_decision
    assert summary["training_eligible"] is False
    assert summary["production_eligible"] is False
    assert summary["week_column_semantics"] == cfg["week_column_semantics"]


def main():
    root = Path(__file__).parent
    cfg = json.loads((root / "config.json").read_text())
    out = root / "results_okx_btc"
    events = pd.read_csv(out / "events.csv")
    controls = pd.read_csv(out / "controls.csv.gz")
    summary = json.loads((out / "summary.json").read_text())
    assert events.week.is_unique
    assert set(controls.week).issubset(set(events.week))
    bars = read_raw(cfg)
    expected, excluded = expected_calendar(bars, cfg)
    assert summary["excluded"] == excluded
    assert list(zip(events.week, events.period)) == expected
    checked_controls = 0
    for event in events.itertuples(index=False):
        local_start = pd.Timestamp(event.week)
        anchor = pd.Timestamp(cfg["anchor_local"])
        assert (local_start - anchor).days % 3 == 0
        assert event.week == local_start.date().isoformat()
        details = check_event(event, bars, cfg)
        batch = controls[controls.week == event.week]
        assert len(batch) == 2 * int(event.control_pairs)
        if len(batch):
            check_controls(event, batch, details, cfg)
            checked_controls += len(batch)
    check_summary(events, controls, summary, cfg)
    print(
        json.dumps(
            {
                "verified_events": len(events),
                "verified_controls": checked_controls,
                "primary_local_excess": {
                    key: summary["periods"][key]["local"]["excess"]
                    for key in ("early", "late", "full")
                },
                "decision": summary["decision"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
