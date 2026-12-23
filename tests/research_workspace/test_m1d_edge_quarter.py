"""No fitting or silent admissions changes in the final full-month prefix."""

import pytest

from yoyo.research_workspace.spike_goal import m1d_edge_quarter as q


def part(keys, cash=1000):
    return {"independent": [{"event": key} for key in keys], "end": cash}


def test_equal_candidates_must_produce_the_same_account():
    assert q.audit(part(["a"]), part(["a"])) == []
    with pytest.raises(AssertionError):
        q.audit(part(["a"]), part(["a"], 1020))


def test_new_gate_never_adds_independent_candidates():
    assert q.audit(part(["z", "a", "b"]), part(["a"])) == ["b", "z"]
    with pytest.raises(AssertionError):
        q.audit(part(["a"]), part(["a", "x"]))


def test_prefix_reuses_previous_calendar_without_overlapping_it():
    cfg, doc = q.setup()
    assert cfg["window"] == ["2022-03-01", "2022-06-01"]
    assert (
        q.o.millis(cfg["window"][1]) == doc["periods"]["first"]["windows"]["prior"][0]
    )
    assert cfg["arms"] == ["base", "m15_edge_reject"]
