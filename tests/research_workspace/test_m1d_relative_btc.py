import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import m1d_relative_btc as x


def test_utc_hour_ignores_the_current_bar_after_the_hour():
    w = x.o.FIVE
    data = np.array([[i * w, 5, 8, 4, 6] for i in range(16)], dtype=float)
    data[11, 4] = 7
    assert x.closed(data, 12 * w, 12) == x.closed(data, 15 * w, 12) == [0, 12 * w, 5, 7]
    assert x.closed(data, 15 * w, 3) == [12 * w, 15 * w, 5, 6]
    with pytest.raises(ValueError):
        x.closed(data[1:], 15 * w, 12)


def test_relative_sign_is_strict_and_needs_the_rejection():
    assert x.weak(1, 100, 99, 10, 10)
    assert x.weak(1, 100, 102, 10, 11)
    assert not x.weak(0, 100, 99, 10, 10)
    assert not x.weak(1, 100, 99, 10, 9)
    assert not x.weak(1, 100, 99, 100, 99)
    assert len(x.config()["arms"]) == 8
