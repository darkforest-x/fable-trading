import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import m1d_common_weeks as m


def test_blocks_share_calendar_and_wrap_without_changing_length():
    cfg = m.config()
    n = len(m.calendar(cfg))
    assert n == 236
    x = m.resample(n, 4, 128, 9)
    assert x.shape == (128, n)
    assert np.all(np.diff(x.reshape(-1, 4), axis=1) % n == 1)
    assert np.array_equal(x, m.resample(n, 4, 128, 9))
    with pytest.raises(ValueError):
        m.resample(n, 0, 2, 9)


def test_joint_limits_preserve_duplicate_columns_and_ratio_of_totals():
    data = np.array(
        [[[[i % 2, 1 + i % 2], [i - 4, 1]]] for i in range(12)], dtype=float
    )
    idx = m.resample(len(data), 1, 1024, 73)
    a = m.limits(data, idx, 0.95)
    b = m.limits(np.repeat(data, 2, axis=1), idx, 0.95)
    assert a[1][0, 0] == pytest.approx(1 / 3)
    assert a[1][0, 1] == pytest.approx(1.5)
    assert a[0] == pytest.approx(b[0])
    assert np.allclose(a[2], b[2])
    assert (b[2] <= b[3] + 1e-12).all()
    with pytest.raises(ValueError):
        m.limits(data, np.zeros((3, len(data)), int), 0.95)
