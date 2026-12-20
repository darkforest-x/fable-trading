import shutil

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_peer_lead as lead


def bid(k, i, price, side=1):
    return dict(i=i, side=side, symbol=k.upper(), price=price)


def event(k, at, release=False, payer=True):
    return dict(time=at, event=k, symbol=k.upper(), kind=int(not release), payer=payer)


def test_strict_relative_return_both_sides_missing_history_and_zero_length():
    x, y = bid("a", 0, 100), bid("b", 1, 20.4)
    marks = {"A": [100, 101], "B": [20, 20.4]}
    assert lead.measure(x, y, marks, 1)["keep"]
    assert not lead.measure(dict(x, side=-1), dict(y, side=-1), marks, 1)["keep"]
    assert lead.measure(x, dict(y, side=-1), {}, 1)["reason"] == "opposite"
    assert lead.measure(x, y, {**marks, "A": [100, 102]}, 1)["reason"] == "tie"
    assert lead.measure(x, y, {**marks, "B": [np.nan, 20.4]}, 1)["reason"] == "missing"
    assert not lead.measure(dict(x, i=1, price=101), y, marks, 1)["keep"]
    with pytest.raises(ValueError):
        lead.measure(x, y, marks, 0)


def test_filtered_quote_leaves_room_and_virtual_quote_remains_until_release():
    terms = {"a": bid("a", 0, 100), "b": bid("b", 1, 49), "c": bid("c", 2, 52)}
    prices = {"A": [100, 101, 102], "B": [50, 49, 1000], "C": [50, 50, 52]}
    events = [event("a", 0), event("b", 1), event("c", 2)]
    decisions = lead.decide(events, terms, prices)
    assert [r["status"] for r in decisions] == ["funded", "filtered", "funded"]
    assert decisions[-1]["peer"] == "a" and decisions[-1]["test"]["reason"] == "lead"
    events[1] = event("b", 1, payer=False)
    assert lead.decide(events, terms, prices)[-1]["status"] == "capacity"
    events.insert(2, event("a", 2, release=True))
    assert lead.decide(events, terms, prices)[-1]["peer"] is None


def test_budget_refusal_is_not_a_funded_reference():
    events = [event("a", 0), event("b", 1)]
    decisions = lead.decide(events, {}, {}, {"a"})
    assert [r["status"] for r in decisions] == ["budget", "funded"]
    assert decisions[-1]["test"] is None


@pytest.mark.skipif(not shutil.which("swiftc"), reason="Requires offline Swift observer")
def test_each_truncated_prefix_matches_exact_ratios_and_swift(tmp_path):
    terms = {"a": bid("a", 0, 100), "b": bid("b", 1, 101), "c": bid("c", 2, 10.3)}
    prices = {"A": [100, 101, 102], "B": [100, 101, 50], "C": [10, 10, 10.3]}
    events = [event("a", 0), event("b", 1), event("c", 2), event("a", 3, release=True)]
    decisions = lead.decide(events, terms, prices)
    assert lead.verify(events, terms, prices, decisions, lead.build(tmp_path)) == [1, 2]
    assert decisions[1]["test"]["reason"] == "tie"
