"""Causality and parity tests for the one M5 ordering contrast."""

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import m1d_m5_hold as a


def sample():
    t = a.o.QUARTER * 2
    bars = np.array(
        [
            [t + i * a.o.FIVE, 9, h, 8, c]
            for i, h, c in [
                (-4, 20, 16),
                (-3, 10, 10),
                (-2, 10, 9.9),
                (-1, 11, 9),
                (0, 500, 300),
            ]
        ],
        dtype=float,
    )
    old = [0, 9] + [0] * 6 + [10, 11]
    return t, bars, old


def test_first_quarter_only():
    t, x, old = sample()
    expected = [10, 10, 11, 10, 9.9, 9, 10]
    assert a.subbars(t, x, old) == expected
    x[0, 1:] = x[-1, 1:] = np.nan
    assert a.subbars(t, x, old) == a.subbars(t, x[1:-1], old) == expected


@pytest.mark.parametrize(
    "which", ["gap", "close", "hi", "invalid", "wrongclock", "duplicate"]
)
def test_fail_closed_on_incomplete_or_disputed_inputs(which):
    t, x, old = sample()
    if which == "gap":
        x = np.delete(x, 2, axis=0)
    if which == "duplicate":
        x[2, 0] = x[1, 0]
    if which == "close":
        old[1] = 0
    if which == "hi":
        old[9] = 20
    if which == "invalid":
        x[1, 2] = np.nan
    if which == "wrongclock":
        t += 1
    with pytest.raises(ValueError):
        a.subbars(t, x, old)


@pytest.mark.parametrize(
    "v,ok",
    [
        ((10, 9, 9, 9, 10), True),
        ((9, 10, 9, 9, 10), True),
        ((9, 9, 9, 9, 10), False),
        ((11, 11, 10, 9, 10), False),
        ((10, 10, 9, 10, 10), False),
    ],
)
def test_exact_edge_and_strict_closes(v, ok):
    assert a.held(*v) == ok


def test_scope_is_fixed_and_no_calendar_overlap():
    cfg = a.config()
    group = a.existing()
    assert tuple(group) == a.w.NAMES
    assert (
        a.o.millis(cfg["dates_utc_exclusive"][-1]) == group["prior"][0][0]["window"][0]
    )
    for x, y in group.values():
        assert x[0]["window"] == y[0]["window"]
        assert set(y[0]["instruments"]) <= set(cfg["symbols"])
        assert set(x[0]["instruments"]).isdisjoint(y[0]["instruments"])


def test_vector_gate_inherits_the_original_liquidity_slice():
    paths = {
        "early": [10, 9, 11, 10, 9, 9, 10],
        "late": [9, 9, 10, 9, 9, 9, 10],
        "tie": [10, 10, 11, 9, 10, 9, 10],
        "none": [8, 9, 9, 8, 8, 8, 10],
    }
    prior = {
        "early": ["all60", "prior20"],
        "late": ["all60", "prior20"],
        "tie": ["all60"],
        "none": [],
    }
    _, labels, _ = a.masks(paths, prior)
    assert set(labels["early"]) == set(a.LABELS)
    assert labels["late"] == prior["late"] and labels["tie"] == prior["tie"]
    assert labels["none"] == []


def test_actual_late_funding_second_cannot_enter_on_the_hour():
    grid = np.asarray([0, 300000, 600000])
    times, amounts, rates = a.h.cash_marks(
        [[7000, 0.001]], grid, np.array([100, 200, 300])
    )
    assert times.tolist() == [7000]
    assert amounts.tolist() == [0.1] and rates.tolist() == [0, 0.0005, 0]


def test_committed_gates_and_matched_fills():
    import csv
    import gzip
    import json

    main = json.loads((a.ROOT / "summary.json").read_text())
    with gzip.open(a.ROOT / "okx60-accounts.json.gz") as f:
        history = json.load(f)
    previous = a.w.read("okx60-accounts.json.gz")["merged"]
    assert history["record"]["facts"] == previous["facts"]
    for n, v in previous["accounts"].items():
        for tag, part in v.items():
            assert history["record"]["accounts"][n][tag] == part
    for folder, record, paths, scores, arms, prefix in [
        (
            a.ROOT,
            history["record"],
            history["subbars"],
            main["total"],
            ["held", "held20"],
            "okx60-",
        ),
        (
            a.EARLY,
            a.read("okx34-accounts.json.gz"),
            a.read("okx34-subbars.json.gz"),
            main["periods"]["separate_34"],
            ["held", "all60"],
            "okx34-",
        ),
    ]:
        assert paths.keys() == record["facts"].keys() == record["gates"].keys()
        for key, v in paths.items():
            tags = record["gates"][key]
            assert ("all60" in tags) == (max(v[:3]) >= v[6] > v[5])
            assert ("held" in tags) == (max(v[:2]) >= v[6] > max(v[4:6]))
            assert ("held20" in tags) == ("prior20" in tags and "held" in tags)
        for tag in arms:
            with (folder / (prefix + tag + ".csv")).open(encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
            assert (
                len(rows)
                == scores[tag]["signals"]
                == sum(tag in v for v in record["gates"].values())
            )
            filled = [
                float(row["净盈亏U"]) for row in rows if row["账户状态"] == "已成交"
            ]
            account = scores[tag]["all"]
            assert sum(filled) == pytest.approx(account["net"])
            assert len(filled) == account["trades"]
            assert sum(v > 0 for v in filled) == account["win"]
            assert abs(account["end"] - 1000 - sum(filled)) < 1e-6
            assert scores[tag]["matched"]["trades"] <= scores[tag]["signals"]
    assert main["passed"] == all(v["held"]["pass"] for v in main["periods"].values())


def test_archives_and_true_funding_boundaries():
    inputs = a.read("okx34-inputs.json.gz")
    signals = a.read("okx34-signals.json.gz")
    assert all(not x["residual_m15_diffs"] for x in inputs["checks"].values())
    seen = set()
    for k, v in inputs["periods"].items():
        ticks = v["funding"]
        assert set(ticks) == set(v["spans"])
        seen.update(ticks)
        for s, x in ticks.items():
            assert x["ticks"] == [[t - t % a.o.FIVE, r] for t, r in x["prints"]]
            if k == "first":
                assert (
                    x["prints"][-1]
                    == inputs["periods"]["second"]["funding"][s]["prints"][0]
                )
        assert all(
            row["symbol"] in ticks for b in signals[k]["batches"] for row in b["rows"]
        )
    assert seen == set(inputs["checks"]) and a.d.REFERENCE not in seen
