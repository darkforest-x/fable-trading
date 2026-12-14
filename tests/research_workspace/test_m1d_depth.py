"""M1-D supply penetration and rejection timing regression tests."""
import numpy as np
import pytest

from yoyo.research_workspace.m1d_depth import rejection_masks


def reject(rows, pct):
    return rejection_masks(np.asarray(rows, dtype=float).T[:, None, :], 100, 110, 90, 111, pct)[1][0]


@pytest.mark.parametrize("high,counts", [(99.9, [False]*3), (100, [True, False, False]),
                                         (101, [True, True, False]), (103, [True]*3)])
def test_depth_is_inclusive_and_uses_the_same_sweep(high, counts):
    bars = [(99, high, 98, 99), (99, 99, 97, 98), (98, 99, 96, 97)]
    assert [reject(bars, p)[0] for p in (0, 10, 30)] == counts


def test_first_touch_survives_until_rejection_without_looking_forward():
    rows = [(99, 103, 98, 102)]*3 + [(99, 99, 97, 98)]*3
    assert reject(rows, 30).tolist() == [False, True]
    assert reject(rows + [(99, 111, 89, 97)]*3, 30).tolist() == [False, True, False]
    assert reject(rows[3:] + rows[:3], 30).tolist() == [False, False]


@pytest.mark.parametrize("bad", [(99, 103, 90, 97), (99, 111, 96, 97), (np.nan,)*4])
def test_invalidation_or_expiry_precedes_touch(bad):
    assert not reject([bad] + [(99, 103, 97, 98)]*5, 0).any()


def test_space_15m_example_only_qualifies_at_edge():
    # Only the 15m range is known. No ordering or fills are inferred.
    rows = np.array([[5312, 5343, 5273, 5276]]).T[:, :, None].repeat(3, axis=2)
    results = [rejection_masks(rows, 5334, 5588, 4748, 5597, p)[1].item() for p in (0, 10, 30)]
    assert results == [True, False, False]
