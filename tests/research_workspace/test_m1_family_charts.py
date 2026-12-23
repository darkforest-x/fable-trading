"""Separately check the favorable-move filter and the three-touch geometry."""

import pytest

from yoyo.research_workspace.spike_goal import m1_family_charts as charts


def test_eth_and_outside_retests_are_separate():
    assert charts.touch(1, 1457.12, 1444, 1455.53) == "held"
    assert charts.touch(1, 1457.12, 1444, 1457.12) == "held"
    assert charts.touch(1, 1457.12, 1444, 1457.13) == "inside"
    assert charts.touch(1, 1457.12, 1444, 1444) == "equal_extreme"
    assert charts.touch(1, 1457.12, 1444, 1443.99) == "new_extreme"
    with pytest.raises(ValueError):
        charts.touch(1, 1457.12, 1460, 1456)


def test_short_geometry_mirrors_long():
    assert charts.touch(-1, 200, 207, 201) == "held"
    assert charts.touch(-1, 200, 207, 199) == "inside"
    assert charts.touch(-1, 200, 207, 208) == "new_extreme"


def test_no_rounding_or_unsigned_filters():
    assert not charts.qualifies(-1, 100, 97)
    assert charts.qualifies(-1, 100, 96.999999)
    assert not charts.qualifies(-1, 100, 110)
    assert not charts.qualifies(1, 0.000001, 0.00000103)
    assert charts.qualifies(1, 0.000001, 0.0000010301)


def test_context_is_split_at_closed_hour_and_four_hour_boundaries():
    import numpy as np

    from yoyo.research_workspace.spike_goal.m1_family_context import (
        DAY,
        HOUR,
        native_context,
    )

    start = 51 * DAY + 5 * HOUR
    end = start + 7 * DAY - HOUR
    times = np.arange(0, end, HOUR)
    values = np.arange(1, 1 + len(times))
    data = np.column_stack((times, values, values + 2, values - 1, values + 1))
    packet = native_context(data, start, end)
    assert packet["hourly"][0][0] == start - 16 * DAY
    assert packet["hourly"][-1][0] + HOUR == end
    assert packet["fourHour"][0][0] == 1 * DAY + 8 * HOUR
    assert packet["fourHour"][-1][0] + 4 * HOUR == end
    assert packet["fourHour"][0][1:] == [33, 38, 32, 37]
    with pytest.raises(ValueError):
        native_context(data[:-1], start, end)
