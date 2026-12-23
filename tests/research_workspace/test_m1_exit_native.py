"""Frozen-entry and full-window guarantees for the four-family exit study."""

import pytest

from yoyo.research_workspace.spike_goal import m1_exit_native as u


def test_full_window_exceeds_either_earlier_exit():
    t = {"symbol": "ABC", "time": 36000000, "i": 10, "end_i": 20, "last": 12, "draw": 1}
    assert u.span(t) == ("ABC", 35700000, 39000000)
    assert u.span(dict(t, last=18)) == u.span(t)


@pytest.mark.parametrize("side", [1, -1])
def test_extension_uses_original_box_not_quote(side):
    t = {"targets": [100, 100 + 10 * side], "side": side}
    assert u.targets(t, 0, 7) == t["targets"]
    assert u.targets(t, 0.618, 7) == [100, 100 + 22.36 * side]
    assert u.targets(t, 1, 7) == [100, 100 + 30 * side]


def test_locked_exit_only_config():
    q, prior = u.config()
    assert q["entries"]["locked"] == prior["selected"]["profit"]
    assert q["entries"]["selective"] == dict(q["entries"]["locked"], D="original")
    assert (q["fractions"][0], q["protect"][0], q["extensions"][0]) == (0.5, "fee", 0)
    assert all(0 < x < 1 for x in q["fractions"])
    assert q["risk"] == [1000, 2, 0.01, 0.75]
