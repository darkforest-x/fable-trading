import itertools

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_risk_recurrence as study


def test_final_release_and_reentry_at_one_time_do_not_make_a_flat_close():
    orders = dict(a=dict(i=1, last=3), b=dict(i=3, last=5), c=dict(i=4, last=5))
    np.testing.assert_array_equal(study.flat_indices(orders, 7), [0, 5, 6])
    nav = np.array([1000., 1000., 499., 1000., 499., 499., 499.])
    assert len(study.separated(nav, np.array([0, 5, 6]))[0]) == 1
    assert len(study.separated(nav, np.array([0, 3, 5, 6]))[0]) == 2


def test_early_and_late_bounds_are_different_and_strict():
    nav = np.array([1000., 499.01, 499., 450., 225., 210.])
    front, back = study.separated(nav, np.array([0, 5]))
    assert front == [(0, 2, 5)]
    assert back == [(0, 3, 5)]
    with pytest.raises(AssertionError):
        study.separated(nav, np.array([0, 2]))


def test_greedy_count_against_all_flat_partitions():
    for trail in itertools.product((20., 49., 110.), repeat=4):
        nav = np.array([100., *trail, 40.])
        for flags in itertools.product([False, True], repeat=4):
            inner = np.flatnonzero(flags)+1
            best = 0
            for length in range(len(inner)+1):
                for cuts in itertools.combinations(inner, length):
                    edges = (0, *cuts, len(nav)-1)
                    count = sum(any(1-nav[t]/nav[s] >= study.m.src.MAX_DD
                                    for s in range(u, v) for t in range(s+1, v+1))
                                for u, v in zip(edges, edges[1:]))
                    best = max(best, count)
            assert len(study.separated(nav, np.r_[0, inner, len(nav)-1])[0]) == best
