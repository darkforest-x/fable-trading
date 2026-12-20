import pytest

from yoyo.research_workspace.spike_goal import mac_v6_m3_release as gate


def make_query(side, count, vote="."):
    q = gate.Q
    return dict(direction=side, ready=0, signal=count*q+q//3, vote=vote, clock=count*q or None)


@pytest.mark.parametrize("side,states,expected", [
    (1, "-.", True), (-1, "+.", True), (1, "+.", False), (-1, "-.", False),
    (1, "--", False), (-1, "+-", False), (1, "..", False),
])
def test_only_current_opposing_to_neutral_transition_relies_on_last_two_closed_cells(side, states, expected):
    q = make_query(side, 2, states[-1])
    assert gate.released(q, states) == (states[0], expected)
    assert gate.released(q, states+"-..") == (states[0], expected)


def test_week_reset_or_stale_transition_cannot_supply_a_confirmation():
    assert gate.released(make_query(1, 0), "") == (None, False)
    assert gate.released(make_query(1, 1), ".+") == (None, False)
    assert gate.released(make_query(1, 3), "-..") == (".", False)
    with pytest.raises(AssertionError):
        gate.released(make_query(1, 2), "-")
    with pytest.raises(AssertionError):
        gate.released(make_query(1, 2), "--")
    with pytest.raises(AssertionError):
        gate.released(dict(make_query(1, 2), clock=3*gate.Q), "-.")
