import pytest

from yoyo.research_workspace.spike_goal import mac_v6_virtual_first_exit as study


def row(k, s, i, releases, paid=True):
    return dict(event=k, symbol=s, i=i, release=releases, last=max(releases), payer=paid, score=60)


def test_virtual_release_can_admit_a_quote_but_stale_notice_cannot_clear_its_replacement():
    rows = [row("a", "X", 1, [5, 3], False), row("b", "B", 2, [3, 8]),
            row("c", "X", 3, [6, 9]), row("d", "X", 5, [7, 8]), row("e", "E", 5, [6, 7])]
    stream = study.notices(rows)
    states = dict(a="virtual", b="funded", c="funded", d="symbol", e="capacity")
    assert study.observe(stream, set(), False)[0]["c"] == "symbol"
    assert study.observe(stream, set(), True) == (states, {"a": 3})
    proof = study.check(rows, stream, states, early=True)
    assert {2, 3} <= set(proof["prefixes"]) and proof["advanced"] == {"a": 3}
    changed = study.reservation_times(rows)
    assert rows[0]["last"] == 5 and changed[0]["last"] == 3 and changed[1:] == rows[1:]
    assert all("release" not in t and "last" not in t for t in stream)
    with pytest.raises(AssertionError):
        study.check(rows, stream, dict(states, c="symbol"), early=True)


def test_simultaneous_releases_and_empty_budget_create_no_false_advancement():
    rows = [row("v", "X", 1, [4, 4], False), row("f", "B", 1, [2, 4]),
            row("a", "C", 2, [3, 5]), row("b", "A", 4, [6, 6]), row("c", "C", 4, [6, 6])]
    stream = study.notices(rows)
    states = dict(v="virtual", f="funded", a="capacity", b="budget", c="funded")
    assert study.observe(stream, {"b"}, True)[0] == states
    assert study.check(rows, stream, states, early=True)["advanced"] == {}
    assert study.observe(stream, {"b"}, False)[0] == states


def test_malformed_exit_notices_are_not_silently_rescheduled():
    for exits in [[1, 3], [3], [4, 5, 6]]:
        with pytest.raises(AssertionError):
            study.notices([row("a", "X", 1, exits, False)])
