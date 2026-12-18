import pytest

from yoyo.research_workspace.spike_goal import confirmation as modes


def test_compare_cannot_change_original():
    current = dict(arm="V4.2", model="M1-C", score=50)
    old = dict(batches=[dict(rows=[current], clocks={"V4.2/watch": 1})])
    rows = [dict(current, swept=True), dict(current, arm=modes.BOTH, swept=False)]
    new = dict(batches=[dict(rows=rows, clocks={"V4.2/watch": 1, "V4.2-both/watch": 1})])
    modes.verify(old, new)
    rows[0]["score"] += 1
    with pytest.raises(AssertionError):
        modes.verify(old, new)
    rows[0]["score"] -= 1
    rows[1].update(model="M1-A", swept=True)
    with pytest.raises(AssertionError):
        modes.verify(old, new)
