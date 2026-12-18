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


def test_reuse_match_requires_identical_protection_and_global_expiry():
    from yoyo.research_workspace.spike_goal import confirmation_capital as cc
    old = dict(event="old", model="M1-C", score=55, symbol="S", draw=0, price=3., side=1,
               stop=2., targets=[4., 5.], end_i=12, time=123, legs=[dict(key="old/0/1")])
    reuse = cc.copier(dict(tickets=[old], alternative=[], instruments={"S": dict(ohlc_sha256="d")}))
    candidate = dict(old, event="new", end_i=10, score=66)
    changed = dict(candidate, stop=1.)
    tickets, alt = reuse("S", "d", {"a":candidate, "b":changed}, 2)
    assert not alt and len(tickets) == 1
    assert tickets[0]["legs"][0]["key"] == "new/0/1"
    assert tickets[0]["score"] == 66 and tickets[0]["end_i"] == 12
    assert not reuse("S", "d", {"a":candidate}, 0)[0]
    with pytest.raises(AssertionError):
        reuse("S", "e", {}, 0)


def test_paid_targets_require_limit_exit_and_follow_parent_leg():
    from yoyo.research_workspace.spike_goal import confirmation_capital as cc
    def fill(draw, first, final):
        return dict(model="M1-C", side=1, net_r=0, draw=draw, matches=2,
                    legs=[dict(key="x/1", reason=final), dict(key="x/0", reason=first)])
    result = cc.targets([fill(0, 4, 1), fill(1, 4, 4), fill(2, 1, 1)])
    assert result["all"]["midpoint"] == 1 and result["matched"]["opposite"] == 0
    assert result["random1"]["opposite"] == 1 and result["random2"]["midpoint"] == 0
    with pytest.raises(AssertionError):
        cc.targets([fill(0, 1, 4)])
