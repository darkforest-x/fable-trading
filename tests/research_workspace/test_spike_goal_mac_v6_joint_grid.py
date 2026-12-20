import pytest

from yoyo.research_workspace.spike_goal import mac_v6_joint_grid as study


def event(k, time, paid=True, bid=True):
    return dict(event=k, time=time, symbol=k, payer=paid, kind=int(bid))


def run(events, blocked, slots, outcomes):
    index = {e["event"]: e for e in events if e["kind"]}
    feedback, decisions = [], {}
    for e in study.requests(events, index, blocked, slots, feedback, decisions):
        k = e["event"]
        if k in outcomes:
            feedback.append((None, outcomes[k]))
    return decisions


def test_a_peer_can_only_block_after_positive_allocation_and_before_release():
    events = [event("a", 1), event("b", 1), event("a", 2, bid=False), event("c", 2)]
    assert list(study.possible(events)) == [("a", "b", 1), ("b", "c", 2)]
    blocked = {"b": {"a"}, "c": {"a"}}
    assert run(events, blocked, 4, {"a": 0, "b": 1, "c": 1}) == dict(a="budget", b="funded", c="funded")
    assert run(events, blocked, 4, {"a": 1, "c": 1}) == dict(a="funded", b="filtered", c="funded")


@pytest.mark.parametrize("slots", [0, 4, 6, 10])
def test_any_open_peer_counts_but_virtual_reservations_do_not(slots):
    events = [event("a", 1), event("b", 2, paid=False), event("c", 3), event("d", 4)]
    blocked = {"c": {"b"}, "d": {"a"}}
    assert run(events, blocked, slots, {"a": 1, "c": 2}) == dict(
        a="funded", b="virtual", c="funded", d="filtered")
    assert run(events, blocked, 2, {"a": 1}) == dict(
        a="funded", b="virtual", c="capacity", d="capacity")


def test_observer_must_respond_before_next_bid():
    with pytest.raises(AssertionError):
        run([event("a", 1)], {}, 2, {})
