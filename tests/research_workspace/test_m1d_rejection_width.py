import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import m1d_rejection_width as rw


def test_width_does_not_use_current_or_future_high():
    when = rw.o.FIVE * 12
    bars = np.zeros((14, 5))
    bars[:, 0] = np.arange(14) * rw.o.FIVE
    bars[:, 2] = [12, 8, 5, 4, 2, 2, 10, 3, 5, 8, 6, 4, 1000, 1001]
    assert rw.highs(when, bars) == rw.highs(when, bars[:12]) == [4, 8, 10, 12]
    with pytest.raises(ValueError):
        rw.highs(when, np.delete(bars, 2, axis=0))
    with pytest.raises(ValueError):
        rw.highs(when + rw.o.FIVE, bars)


def test_closed_rejection_is_nested_and_strict():
    assert rw.config()["arms"] == list(rw.LABELS)
    assert [rw.width_gate(4, 8, 10, 12, 7, 8, 20, i) for i in range(4)] == [
        False,
        True,
        True,
        True,
    ]
    for i in range(4):
        assert not rw.width_gate(4, 8, 10, 12, 8, 8, 20, i)
        assert not rw.width_gate(4, 8, 10, 12, 7, 8, 21, i)
        assert not rw.width_gate(4, 8, 10, 12, 7, 8, 0, i)
