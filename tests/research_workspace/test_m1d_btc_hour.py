"""Protect the time boundary, feature polarity and fixed joint eligibility."""

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import m1d_btc_hour as b


def test_closed_hour_includes_exact_boundary_and_ignores_later_ticks():
    h = b.HOUR
    values = np.array(
        [[0, 20, 21, 10, 18], [h, 18, 20, 17, 19], [2 * h, 15, 25, 12, 13]]
    )
    assert b.completed_hour(values, h) == [0, h, 20, 18]
    assert b.completed_hour(values, 2 * h - 1) == [0, h, 20, 18]
    assert b.completed_hour(values, 2 * h) == [h, 2 * h, 18, 19]
    values[1:, 1:] = 10000
    assert b.completed_hour(values, h + h // 4) == [0, h, 20, 18]
    with pytest.raises(ValueError):
        b.completed_hour(values[1:], h)


def test_no_equality_or_forcing_a_short_without_rejection():
    assert b.apply_gate(1, 17, 16)
    assert not any(
        (b.apply_gate(0, 17, 16), b.apply_gate(1, 17, 17), b.apply_gate(1, 17, 18))
    )


def test_calendar_is_the_frozen_adjacent_year():
    cfg = b.config()
    assert cfg["dates_utc_exclusive"] == ["2024-06-01", "2024-12-01", "2025-06-01"]
    assert len(cfg["symbols"]) == 34 and b.d.REFERENCE not in cfg["symbols"]
