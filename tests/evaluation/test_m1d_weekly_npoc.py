"""Boundary, clock, selection and paired-estimator tests for M1-D attribution."""

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from yoyo.evaluation import m1d_weekly_npoc as m


def prefix():
    x = np.tile([105, 110, 100, 105], (336, 1))
    x[312, 1] = 111
    return x * m.SCALE


def test_calendar_uses_ny_local_week_not_fixed_168_hours():
    for day, hours in [("2024-03-11", 167), ("2024-11-04", 169)]:
        a, b = m.bounds(day)
        assert b - a == hours * 3600000
    with pytest.raises(ValueError):
        m.bounds("2024-03-10")


def test_profile_tie_rounding_missing_and_insufficient_ticks():
    t = np.arange(12) * m.STEP
    bars = np.tile([110, 180, 100, 105], (12, 1)) * m.SCALE
    end = 12 * m.STEP
    assert m.previous(t, bars, 0, end, 1) == (140 * m.SCALE, None)
    assert m.previous(t, bars, 0, end, 2) == (None, "narrow_prior")
    assert m.previous(t[1:], bars[1:], 0, end, 1) == (None, "missing_prior")
    assert m.previous(np.delete(t, 3), np.delete(bars, 3, axis=0), 0, end, 1) == (
        None,
        "missing_prior",
    )


def test_monday_and_final_msb_low_inclusive_no_later_data():
    bars = prefix()
    target = 98 * m.SCALE
    assert m.classify(bars, 312, target, None)["state"] == "below"
    assert m.classify(bars, 312, 120 * m.SCALE, None)["state"] == "above"
    assert m.classify(bars, 312, None, "missing_prior")["state"] == "missing_prior"
    for i in [0, -1]:
        x = bars.copy()
        x[i, 2] = target
        assert m.classify(x, 312, target, None)["state"] == "touched"


def test_review_uses_only_closes_before_sweep_and_strict_extension():
    x = prefix()
    x[[299, 311], 1:4] = np.array([111, 101, 111]) * m.SCALE
    x[312, 1] = 11618 * (m.SCALE // 100)
    assert m.classify(x, 312, None, "narrow_prior")["review"]
    x[312, 1] += 1
    assert not m.classify(x, 312, None, "narrow_prior")["review"]
    x[312, 1] -= 1
    x[311, 3] = 110 * m.SCALE
    assert not m.classify(x, 312, None, "narrow_prior")["review"]


def test_after_msb_hit_does_not_revive_or_remove_the_signal(monkeypatch):
    a, b = m.bounds("2024-03-11")
    t = np.arange(a, b + 339 * m.STEP, m.STEP)
    arr = np.tile([100.0, 135.0, 55.0, 110.0], (len(t), 1))
    arr[-339:-3] = prefix() / m.SCALE
    arr[-3:] = [105, 111, 88, 102]
    cov = SimpleNamespace(first=t[0], last=t[-1], bars=len(t), gaps=0, tick=1)
    w = pd.DataFrame(
        [
            {
                "week": "2024-03-11",
                "sweep_ms": b + 312 * m.STEP,
                "confirm_ms": b + 336 * m.STEP,
                "anchor": 110,
                "raw_target": 100,
                "raw_stop": 111 * 1.0015,
                "status": "fill",
                "entry_i": len(t) - 1,
                "entry_ms": t[-1] + m.STEP,
                "signal_close": 102,
                "target": 100,
                "entry": 102,
            }
        ]
    )
    monkeypatch.setattr(m.parent, "load_data", lambda *_: (t, arr.T))
    (event,) = m.label_symbol(("okx26", "TEST", w, cov))
    assert (
        event["state"] == "below" and event["hit_by_entry"] and event["at_or_below_tp"]
    )
    arr[-3:, 2] = 101
    (event,) = m.label_symbol(("okx26", "TEST", w, cov))
    assert event["state"] == "below" and not event["hit_by_entry"]


def test_matched_contrast_is_nested_and_order_weighted():
    g = pd.DataFrame(
        {
            "week": ["a", "a", "b", "b", "b"],
            "net_r": [1, 0, 2, 0, 0],
            "excess": [0, -1, 0, -2, -2],
            "on_list": [True, False, True, False, False],
        }
    )
    result = m.stats.contrast(g, ["a", "b"])
    assert result["net_r_delta"] == pytest.approx(1.5 - 3 / 5)
    assert result["excess_delta"] == pytest.approx(1.0)
    assert result["excess_lo"] == pytest.approx(0.5)
    assert result["excess_hi"] == pytest.approx(4 / 3)


def test_parent_anchor_tracks_the_active_outer_supply_edge():
    x = prefix()
    x[312, 1] = 117 * m.SCALE
    row = m.classify(x, 312, None, "missing_prior")
    w = SimpleNamespace(
        symbol="TEST",
        confirm_ms=0,
        anchor=116.18,
        raw_stop=117 * 1.0015,
        raw_target=100,
    )
    m.verify_anchor(w, row)
    w.anchor = 110
    with pytest.raises(ValueError, match="bound drift"):
        m.verify_anchor(w, row)
