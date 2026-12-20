import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_peer_profit as peer


def test_previous_uses_only_closed_leg_money_and_funding_before_the_quote():
    ticket = dict(symbol="A", i=1, price=100., risk=2., side=1,
                  legs=[dict(j=2, net=.8), dict(j=3)])
    market = {"A": (np.array([1., 100., 102., np.nan]), np.array([1., .9, .01, np.nan]))}
    assert peer.previous(ticket, market, 1) is None
    assert peer.previous(ticket, market, 2) == pytest.approx(-.05)
    assert peer.previous(ticket, market, 3) == pytest.approx((.8+(2.-1.02-.1)/2)/2)
    ticket.update(side=-1)
    assert peer.previous(ticket, market, 3) == pytest.approx((.8+(-2.+1.02-.1)/2)/2)


def test_rejected_entry_holds_seat_but_cannot_confirm_another_order():
    rows = [dict(event=k, symbol=s, i=i, last=z, score=60, payer=True, price=100., risk=2., offset=0)
            for k, s, i, z in [("a", "A", 1, 5), ("b", "B", 1, 2), ("c", "B", 2, 3),
                                ("d", "C", 2, 3), ("e", "A", 3, 9), ("f", "B", 3, 4),
                                ("g", "B", 4, 6), ("h", "C", 5, 7)]]
    events = peer.priority.stream(rows)
    values = {1: None, 2: 0., 3: 1., 4: -1.}
    log = []

    def mark(key, when):
        log.append((key, when))
        return values[when]

    out = peer.decide(events, mark)
    assert log == [("a", i) for i in values]
    assert [v["status"] for v in out] == ["funded", "virtual", "virtual", "capacity",
                                          "symbol", "funded", "virtual", "funded"]
    tape = np.array([[0.], [.01], [-.02], [np.nan]])
    assert set(peer.verify(rows, tape, events, out)) >= {1, 2, 3, 4}
    tape[1, 0] = -.01
    with pytest.raises(AssertionError):
        peer.verify(rows, tape, events, out)


def test_empty_budget_does_not_reserve_a_seat_or_unlock_a_later_peer():
    rows = [dict(event=k, symbol=k, i=i, last=z, score=60, payer=True, price=100., risk=2., offset=off)
            for k, i, z, off in [("a", 1, 4, 0), ("b", 2, 5, 4), ("c", 3, 4, 8), ("d", 4, 5, 10)]]
    # The second quote has a positive prior mark but insufficient current budget.
    tape = np.array([[.001, .5, 1.], [-.191, .5, 1.], [.19, .5, 1.], [0., 0., 0.],
                     [0., .5, 1.], [0., .5, 1.], [0., .5, 1.], [0., 0., 0.],
                     [0., .5, 1.], [0., 0., 0.], [0., .5, 1.], [0., 0., 0.]])
    events = peer.priority.stream(rows)
    decisions, gate, ledger = peer.funded_path(events, lambda k, i: .1 if i == 2 else -19.,
                                              (rows, tape, 6, 2, 19), "2/8")
    assert ledger[3] == dict(a="funded", b="budget", c="virtual", d="funded")
    assert gate == dict(a=True, b=True, c=False, d=True)
    assert decisions[-1]["peer"] is None
    peer.verify(rows, tape, events, decisions)
