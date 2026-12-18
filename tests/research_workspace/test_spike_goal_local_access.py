import pytest

from yoyo.research_workspace.spike_goal import local_access as a


def test_held_busy_and_occupied_slots_are_separate():
    actual = dict(accepted=[dict(event="x"),dict(event="y")],
                  skips=[["a","busy"],["b","capacity"],["c","capacity"]])
    oracle = dict(trades=3,accepted=[dict(event=k) for k in "yac"])
    assert a.overlap(actual,oracle)==dict(held=1,busy=1,capacity=1)


def test_every_witness_event_requires_agreement_with_the_input_tape():
    actual = dict(accepted=[dict(event="x")],skips=[])
    with pytest.raises(KeyError):
        a.overlap(actual,dict(trades=1,accepted=[dict(event="unknown")]))
    with pytest.raises(AssertionError):
        a.overlap(actual,dict(trades=2,accepted=[dict(event="x")]*2))
