import itertools

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_virtual_ceiling as limit


def ticket(key, i, z, payer, symbol=None, score=70):
    return dict(event=key, symbol=symbol or key, i=i, last=z, payer=payer, score=score)


def test_funded_sequences_match_all_eviction_instructions_and_release_by_id():
    rows = [ticket("a", 1, 6, False), ticket("b", 2, 7, False),
            ticket("c", 3, 5, True), ticket("d", 4, 9, True, "a"),
            ticket("e", 5, 8, True), ticket("f", 7, 9, True, "b"),
            ticket("g", 9, 11, True)]
    blocks = list(limit.sections(rows))
    assert [b[:2] for b in blocks] == [(0, 6), (6, 7)]
    expected = set()
    events = limit.priority.stream(rows)
    for actions in itertools.product(("", "a", "b"), repeat=4):
        choices = [(k, s) for k, s in zip("cdef", actions) if s]
        try:
            accepted = limit.replay(events, choices)
        except AssertionError:
            continue
        expected.add(tuple(accepted))
    paths = set()
    for left, right in itertools.product(blocks[0][2], blocks[1][2]):
        names = tuple(rows[j]["event"] for j in left+right)
        assert limit.replay(events, blocks[0][2][left]+blocks[1][2][right]) == list(names)
        paths.add(names)
    assert paths == expected and len(paths) > 2
    with pytest.raises(AssertionError):
        limit.replay(events, [("c", "a"), ("d", "c")])
    with pytest.raises(AssertionError):
        limit.replay(events, [("d", "a")])


def test_delaying_replacement_can_beat_strict_score_and_cannot_use_future_funded_exit():
    rows = [ticket("a", 1, 6, False), ticket("b", 1, 6, True),
            ticket("c", 2, 4, True, score=80), ticket("d", 3, 5, True, score=90)]
    path = []
    for t, amount in zip(rows, (0., 0., -.01, .02)):
        t.update(price=100., risk=2., offset=len(path), pnl=dict(gross=amount*100, net=amount*100,
                                                              funding=0., friction=0., fees=0.))
        path.extend([[0., .5, 1.]]*(t["last"]-t["i"]))
        path.append([amount, 0., 0.])
    events = limit.priority.stream(rows)
    chosen, _ = limit.priority.decide(events, True)
    ref = dict(events=events, decisions=chosen, base=dict(orders=[rows[1]], end=1000.),
               priority=dict(orders=rows[1:3], end=930.))
    out = limit.solve(rows, np.asarray(path), 7, ref)
    assert out["actions"] == [("d", "a")]
    assert out["upper"] == pytest.approx(1140.)
    assert out["alternatives"] == 3
