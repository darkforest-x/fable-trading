import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_alert_interval as study


def test_arrival_can_trigger_first_failure_only_for_the_preceding_admission():
    nav = np.array([100., 99., 55., 49., 25., 90.])
    assert list(study.intervals(nav, [1, 3, 4], 3)) == [(1, 3, 3, 0, 100., True)]
    with pytest.raises(AssertionError):
        list(study.intervals(nav, [1, 3], 4))
    with pytest.raises(ValueError):
        list(study.intervals(nav, [1, 1], 3))


def test_drawdown_peak_is_carried_and_the_worst_ratio_can_follow_a_higher_low():
    nav = np.array([110., 99., 88., 150., 100., 120., 111.])
    rows = list(study.intervals(nav, [1, 4], None))
    assert rows == [(1, 4, 4, 3, 110., False), (4, 6, 6, 3, 150., False)]


def test_left_entry_cost_excluded_and_terminal_pnl_held_flat():
    t = dict(i=2, last=4, symbol="S", side=-1)
    order = dict(i=2, risk=30., units=10., net=15.)
    signed = np.array([-.1, .2, .5])
    assert study.movement(t, order, signed, 2, 8)["net_change"] == pytest.approx(18.)
    assert study.movement(t, order, signed, 3, 4)["net_change"] == pytest.approx(9.)


def test_both_margin_identities_account_for_arrival_and_projection_error():
    v = study.reconcile(100., 120., 75., 140., 160., 60., -15., -8., 2.)
    assert v["margin"] == pytest.approx(75.-.499*140.)
    assert v["floor_increase"] == pytest.approx(.499*20.)
    assert v["mark_gap"] == 15. and v["peak_gap"] == pytest.approx(20.*.499)
    with pytest.raises(AssertionError):
        study.reconcile(100., 120., 75., 140., 160., 60., -15., -8., 0.)
