import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_symbol_replace as study


def row(event, symbol, i, last, paid=True, score=70, offset=0):
    return dict(event=event, symbol=symbol, i=i, last=last, payer=paid, score=score,
                offset=offset, risk=2., price=100.)


def test_same_symbol_replaces_only_a_virtual_reservation_and_ignores_stale_release():
    rows = [row("a", "X", 1, 4, False), row("b", "B", 1, 7), row("c", "C", 2, 5),
            row("d", "X", 3, 6), row("e", "X", 4, 5), row("f", "F", 5, 6),
            row("g", "X", 6, 9)]
    stream = study.prior.priority.stream(rows)
    old, new = [study.decide(stream, mode) for mode in (False, True)]
    assert [v["status"] for v in new] == ["virtual", "funded", "capacity", "funded",
                                          "symbol", "capacity", "funded"]
    assert old[3]["status"] == "symbol" and old[4]["status"] == "funded"
    assert new[3]["displaced"] == "a"
    assert study.counts(new) == dict(funded=2, full_virtual=1, same_virtual=1, same_paid=1, full_paid=1)
    assert {2, 3} <= set(study.clipped(stream, new))
    new[3]["displaced"] = "b"
    with pytest.raises(AssertionError):
        study.clipped(stream, new)


def test_same_quote_priority_keeps_existing_real_orders_and_does_not_promote_virtual_ones():
    rows = [row("a", "X", 2, 9, False, 100), row("b", "X", 2, 7, False, 90),
            row("d", "X", 2, 5), row("c", "X", 2, 6)]
    result = study.decide(study.prior.priority.stream(rows), True)
    assert [d["event"] for d in result] == list("abcd")
    assert [d["status"] for d in result] == ["virtual", "symbol", "funded", "symbol"]
    assert result[2]["displaced"] == "a"


def test_failed_replacement_leaves_incumbent_virtual_until_an_affordable_attempt():
    rows = [row("a", "A", 1, 4), row("v", "B", 1, 5, False),
            row("b", "B", 2, 5, offset=4), row("c", "B", 3, 4, offset=8)]
    tape = np.array([[.001, .5, 1.], [-.191, .5, 1.], [.19, .5, 1.], [0., 0., 0.],
                     [0., .5, 1.], [0., .5, 1.], [0., .5, 1.], [0., 0., 0.],
                     [0., .5, 1.], [0., 0., 0.]])
    stream = study.prior.priority.stream(rows)
    decisions, states, requests, ledger = study.resolve(stream, rows, tape, 6, "2/8", 19)
    assert states == dict(a="funded", v="virtual", b="budget", c="funded")
    assert decisions[2]["displaced"] is None and decisions[3]["displaced"] == "v"
    assert [r["event"] for r in requests] == ["a", "b", "c"]
    assert [r["event"] for r in ledger[2]] == ["a", "c"]
    assert set(study.clipped(stream, decisions)) >= {1, 2, 3}
