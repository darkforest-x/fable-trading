import itertools

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_peer_payer as peer


def row(key, i, last, sign, side=1, symbol=None):
    return dict(event=key, i=i, last=last, sign=sign, side=side, score=1,
                symbol=symbol or key, payer=True, risk=2., price=100.)


def test_only_an_older_open_payer_can_confirm_a_receiver():
    a = row("a", 1, 5, 1)
    b = row("b", 2, 6, -1)
    assert peer.sponsors([a, b]) == {"b": "a"}
    for change in (dict(i=1), dict(i=5), dict(side=-1), dict(symbol="a"), dict(sign=0)):
        assert peer.sponsors([a, dict(b, **change)]) == {}
    assert peer.sponsors([a, b, row("c", 5, 7, -1)]) == {"b": "a"}
    assert peer.sponsors([a, b, row("c", 3, 4, -1)]) == {"b": "a"}
    assert peer.sponsors([a, b], through=1) == {}
    assert peer.sponsors([dict(a, last=8), dict(b, last=9)], through=2) == {"b": "a"}


def test_virtual_upper_bound_keeps_original_losers_and_all_same_seat_conflicts():
    rows = [row("a", 1, 3, 1), row("b", 1, 3, -1), row("c", 1, 3, 1),
            row("d", 3, 5, -1), row("e", 3, 5, -1)]
    path = []
    for r, amount in zip(rows, (-.01, .02, .50, .01, -.02)):
        r.update(offset=len(path), pnl=dict(net=100*amount, gross=100*amount, fees=0.,
                                           friction=0., funding=0.))
        path.extend([[0., .5, 1.], [0., .5, 1.], [amount, 0., 0.]])
    tape = np.asarray(path)
    nav, _, _, states = peer.ceiling.run(peer.payment(rows, {}), tape, 6)
    bound = peer.additions(rows, tape, 6, states, dict(end=nav[-1]))
    assert bound["witness"]["trades"] == 3 and bound["witness"]["win"] == 2
    results = []
    for mask in itertools.product([True, False], repeat=3):
        extras = {k for k, v in zip("bde", mask) if v}
        curve, _, _, status = peer.ceiling.run(peer.payment(rows, extras), tape, 6)
        assert status["a"] == "funded" and status["c"] == "capacity"
        results.append(curve[-1])
    assert bound["upper"] == pytest.approx(max(results))
