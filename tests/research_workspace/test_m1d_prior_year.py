"""Clock, continuity and reproducibility tests for the locked prior year."""

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import m1d_prior_year as m


def test_exact_payment_does_not_appear_before_its_actual_timestamp():
    grid = np.arange(5) * m.o.FIVE
    close = np.array([10.0, 11.0, 12.0, 13.0, 14.0])
    pairs = [[grid[1] + 1000, 0.01], [grid[3], -0.02]]
    _, cash, rates = m.cash_marks(pairs, grid, close)
    assert cash.tolist() == pytest.approx([0.11, -0.26])
    assert (rates * close).tolist() == pytest.approx([0, 0, 0.11, -0.26, 0])
    close[2] = 100.0
    assert (m.cash_marks(pairs, grid, close)[2] * close).tolist() == pytest.approx(
        [0, 0, 0.11, -0.26, 0]
    )


def test_print_after_exit_is_not_charged_and_close_time_is_inclusive():
    g = m.o.FIVE
    q = {"funding": {"X": {"prints": [[g, 0.01], [2 * g + 1000, 0.02], [3 * g, 0.03]]}}}
    t = {
        "symbol": "X",
        "side": 1,
        "time": g,
        "risk": 1.0,
        "net_r": -0.35,
        "legs": [
            {"exit_time": 2 * g, "key": "a", "funding": 0.2, "net": -0.2},
            {"exit_time": 3 * g, "key": "b", "funding": 0.5, "net": -0.5},
        ],
    }
    book = {"tickets": [t], "alternative": []}
    arr = np.tile([0.0, 10.0, 10.0, 10.0, 10.0], (4, 1))
    arr[:, 0] = np.arange(4) * g
    _, audit = m.actual_charges(q, book, {"X": arr})
    assert len(audit) == 1 and t["legs"][0]["funding"] == 0
    assert t["net_r"] == pytest.approx(-0.25)
    assert t["nominal_net_r"] == -0.35


def test_snapshot_guard_keeps_original_evidence(tmp_path):
    p = tmp_path / "x.json.gz"
    m.save(p, {"x": 1})
    m.save(p, {"x": 1})
    with pytest.raises(AssertionError):
        m.save(p, {"x": 2})


def test_overlap_is_not_treated_as_new_calendar_evidence():
    v = m.rolling(dict(enumerate([1.0, 1.0, 1.0, 1.0, 1.0, -6.0, 7.0])))
    assert v["six_month_windows"] == 2 and v["six_month_positive"] == 1
    assert v["six_month_min"] == -1.0


def test_half_years_are_contiguous_and_never_enter_the_selection_year():
    conf = m.config()
    _, fw, _ = m.o.load_adapter()
    periods = m.frames(fw, conf)
    assert [len(q["spans"]) for q in periods.values()] == [15, 16]
    assert len(set(m.limits(periods))) == 93
    assert periods["second"]["windows"]["prior"][1] == m.o.millis("2024-06-01")
    for q in periods.values():
        for b in q["schedule"]:
            assert b["cutoff"] < q["windows"]["prior"][1]
            for s in set(q["symbols"]) - set(b["missing"]):
                assert q["spans"][s]["first_week"] <= b["start"]
