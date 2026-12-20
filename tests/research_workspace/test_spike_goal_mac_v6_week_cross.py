from datetime import datetime, timezone

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_week_cross as study


def window(month=3, day=9, hour=4):
    t = int(datetime(2026, month, day, hour, tzinfo=timezone.utc).timestamp()*1000)
    return t + np.arange(3)*study.m.o.FIVE


@pytest.mark.parametrize("side,prior,close,want", [
    (1, 99, 101, True), (1, 100, 101, True), (1, 99, 100, False), (1, 101, 102, False),
    (-1, 101, 99, True), (-1, 100, 99, True), (-1, 99, 98, False), (-1, 101, 100, False)])
def test_signed_cross_ends_on_confirmation_and_uses_new_york_boundary(side, prior, close, want):
    for grid in (window(), window(11, 2, 5)):
        result = study.signal(grid, [100., prior, close], int(grid[-1]), side)
        assert result["boundary"] == grid[0] and result["supplement"] == want


def test_missing_start_not_padded_and_future_price_never_accepted():
    grid = window()
    assert study.signal(grid[1:], [99., 101.], int(grid[-1]), 1)["reason"] == "missing"
    assert study.signal(grid-2*study.m.o.FIVE, [90., 99., 101.], int(grid[0]), 1)["reason"] == "boundary"
    with pytest.raises(ValueError):
        study.signal(grid, [99., 101., 102.], int(grid[1]), 1)
    with pytest.raises(ValueError):
        study.signal(grid, [100., np.nan, 102.], int(grid[-1]), 1)
    with pytest.raises(ValueError):
        study.signal(grid[::2], [100., 102.], int(grid[-1]), 1)
