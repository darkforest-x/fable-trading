"""Independently audit monthly TPO events, controls and quarterly summaries."""

import hashlib
import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).parent
CONFIG = ROOT / "config.json"
OUT = ROOT / "results_okx_btc"
THREE_DAY_CHECK = ROOT.parent / "exp-btc-3d-tpo-magnet-20261214-v1" / "check.py"
SPEC = importlib.util.spec_from_file_location("btc_3d_check", THREE_DAY_CHECK)
three_day = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(three_day)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def month_start(value):
    return value.normalize().replace(day=1)


def expected_calendar(bars, cfg):
    """Rebuild month inclusion from raw timestamps without using the builder."""
    zone = cfg["timezone"]
    sample_start, cut, sample_end = [
        pd.Timestamp(cfg[key]).tz_convert(zone) for key in ("start", "split", "end")
    ]
    dates = pd.date_range(
        month_start(sample_start) - pd.DateOffset(months=1),
        month_start(sample_end) + pd.DateOffset(months=1),
        freq="MS",
    )
    included, excluded = [], []

    def complete(left, right):
        first = bars.index.searchsorted(left)
        last = bars.index.searchsorted(right)
        expected = int(
            (right.tz_convert("UTC") - left.tz_convert("UTC")).total_seconds() // 60
        )
        return last - first == expected

    for i in range(1, len(dates) - 1):
        left, right = dates[i], dates[i + 1]
        if left < sample_start or right > sample_end:
            continue
        reasons = []
        if not complete(dates[i - 1], left):
            reasons.append("profile_gap")
        if not complete(left, right):
            reasons.append("observation_gap")
        if left < cut < right:
            reasons.append("split")
        value = (left.date().isoformat(), "early" if right <= cut else "late")
        if reasons:
            excluded.append({"week": value[0], "reason": "+".join(reasons)})
        else:
            included.append(value)
    return included, excluded


def check_event(event, bars, cfg):
    zone = cfg["timezone"]
    start = pd.Timestamp(event.week).tz_localize(zone)
    previous = start - pd.DateOffset(months=1)
    end = start + pd.DateOffset(months=1)
    prior = three_day.positions(bars, previous, start)
    future = three_day.positions(bars, start, end)
    low, high, counts, row, poc = three_day.profile(prior, cfg)
    mark = int(future.open.iloc[0])

    for key, actual, expected in (
        ("open", event.open, mark * cfg["tick"]),
        ("poc", event.poc, poc * cfg["tick"]),
        ("prior_low", event.prior_low, low * cfg["tick"]),
        ("prior_high", event.prior_high, high * cfg["tick"]),
    ):
        three_day.close(actual, expected)
    assert int(event.row) == row
    assert int(event.row_count) == int(counts[row])
    assert int(event.peak_ties) == int((counts == counts[row]).sum())
    assert int(event.profile_blocks) == len(prior) // cfg["minutes_per_block"]
    assert int(event.observation_minutes) == len(future)

    values = three_day.path(future.high.to_numpy(), future.low.to_numpy(), mark, poc)
    opposite = three_day.first_hit(
        future.high.to_numpy(), future.low.to_numpy(), 2 * mark - poc
    )
    assert int(event.side) == int(np.sign(poc - mark))
    assert int(event.mid_side) == int(np.sign(low + high - 2 * mark))
    assert int(event.opposite_min) == opposite
    assert event.race == (
        three_day.race(values["hit_min"], opposite) if mark != poc else "at_open"
    )
    for key, expected in values.items():
        three_day.close(getattr(event, key), expected)
    three_day.close(event.distance_bp, 10000 * abs(poc - mark) / mark)
    return low, high, counts, poc, mark, future


def check_controls(event, batch, details, cfg):
    low, high, counts, poc, mark, future = details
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
    target_rows = three_day.row_of(targets, low, high, cfg["rows"])
    assert (counts[target_rows] > 0).all()
    assert (counts[target_rows] < counts.max()).all()
    by_offset = batch.set_index("offset_ticks", verify_integrity=True)
    future_high, future_low = future.high.to_numpy(), future.low.to_numpy()
    for offset, target in zip(offsets, targets):
        control = by_offset.loc[int(offset)]
        three_day.close(control.price, int(target) * cfg["tick"])
        labels = three_day.path(future_high, future_low, mark, int(target))
        for key, expected in labels.items():
            three_day.close(getattr(control, key), expected)


def local_contrast(events, controls, cfg):
    if controls.empty:
        return {"n": 0}
    control_hits = controls.assign(touched=controls.hit_min.ge(0).astype(float))
    rates = control_hits.groupby("week").touched.mean()
    matched = events[events.week.isin(rates.index)]
    actual = matched.hit_min.ge(0).to_numpy(dtype=float)
    control = matched.week.map(rates).to_numpy(dtype=float)
    diff = actual - control
    groups = pd.PeriodIndex(matched.week, freq="Q").asi8
    _, inverse = np.unique(groups, return_inverse=True)
    totals = np.bincount(inverse, weights=diff)
    sizes = np.bincount(inverse)
    rng = np.random.default_rng(cfg["seed"])
    draws = rng.integers(len(totals), size=(cfg["bootstrap"]["draws"], len(totals)))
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
        )
        if np.ptp(means) > 1e-12
        else None,
        "groups": len(totals),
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
        calculated = local_contrast(event_part, control_part, cfg)
        for key, value in calculated.items():
            actual = recorded["local"][key]
            if isinstance(value, list):
                np.testing.assert_allclose(actual, value, atol=1e-12, rtol=0)
            elif value is None:
                assert actual is None
            elif isinstance(value, float):
                three_day.close(actual, value, 1e-12)
            else:
                assert actual == value
    early, late = [summary["periods"][name]["local"] for name in ("early", "late")]
    if all(
        item["ci"][0] > 0 and item["nonzero_groups"] >= 10 for item in (early, late)
    ):
        expected_decision = "promising_historical_only"
    elif all(item["ci"][1] < 0 for item in (early, late)):
        expected_decision = "rejected"
    assert summary["decision"] == expected_decision
    assert summary["training_eligible"] is False
    assert summary["production_eligible"] is False
    assert summary["week_column_semantics"] == cfg["week_column_semantics"]
    assert summary["cluster_unit"] == cfg["bootstrap"]["unit"]


def check_receipt(cfg):
    receipt = json.loads((OUT / "receipt.json").read_text())
    assert receipt["generator_commit"]
    assert receipt["config_sha256"] == digest(CONFIG)
    assert receipt["builder_sha256"] == digest(
        Path(__file__).resolve().parents[3] / "yoyo/evaluation/btc_month_tpo_magnet.py"
    )
    for name in ("summary.json", "events.csv", "controls.csv.gz"):
        assert receipt["sha256"][name] == digest(OUT / name)


def main():
    cfg = json.loads(CONFIG.read_text())
    events = pd.read_csv(OUT / "events.csv")
    controls = pd.read_csv(OUT / "controls.csv.gz")
    summary = json.loads((OUT / "summary.json").read_text())
    assert events.week.is_unique
    assert set(controls.week).issubset(set(events.week))
    bars = three_day.read_raw(cfg)
    expected, excluded = expected_calendar(bars, cfg)
    assert summary["excluded"] == excluded
    assert list(zip(events.week, events.period)) == expected
    verified_controls = 0
    for event in events.itertuples(index=False):
        month = pd.Timestamp(event.week)
        assert month.day == 1
        details = check_event(event, bars, cfg)
        batch = controls[controls.week == event.week]
        assert len(batch) == 2 * int(event.control_pairs)
        if len(batch):
            check_controls(event, batch, details, cfg)
            verified_controls += len(batch)
    check_summary(events, controls, summary, cfg)
    check_receipt(cfg)
    print(
        json.dumps(
            {
                "verified_months": len(events),
                "verified_controls": verified_controls,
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
