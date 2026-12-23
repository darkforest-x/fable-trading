import pytest

from yoyo.research_workspace.spike_goal import m1d_settled_sign as f


def test_paid_before_close_no_same_clock_or_backdated_print():
    series = {
        "ticks": [[0, -1], [10, 1], [20, -1]],
        "prints": [[1, -1], [14, 1], [20, -1]],
    }
    assert f.previous(series, 1) is None
    assert f.previous(series, 12) == [1, -1]
    assert f.previous(series, 14) == [1, -1]
    assert f.previous(series, 15) == [14, 1]
    assert f.previous(series, 20) == [14, 1]
    assert f.previous({"ticks": series["ticks"]}, 10) == [0, -1]
    with pytest.raises(ValueError):
        f.previous({"ticks": [[1, 3], [1, 4]]}, 2)


def test_sign_and_rejection_are_both_mandatory_without_rank():
    assert f.signs(10, 9, 10, 1e-9)
    assert not f.signs(10, 9, 10, 0)
    assert not f.signs(10, 9, 10, -1)
    assert not f.signs(9, 9, 10, 1)
    assert not f.signs(11, 10, 10, 1)
    assert f.config()["risk"] == [1000, 2, 0.01, 0.75]


def test_all_room_events_have_a_prior_realized_funding_print():
    inputs = f.inputs(f.pairs())
    assert len(inputs) == 303
    assert {z["clock"] for z in inputs.values()} == {"prints", "ticks"}
    assert all(z["prior"] and z["prior"][0] < z["t"] for z in inputs.values())
