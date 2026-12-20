from itertools import combinations

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_prior_retention as study


def book():
    tape, rows = [], []
    for j, (symbol, i, moves) in enumerate([
            ("X", 1, [.001, -.19, .13, .01]), ("Y", 2, [0., .01, .04]),
            ("X", 2, [0., .03]), ("Z", 2, [0., .05, -.07]),
            ("W", 3, [0., .01]), ("X", 4, [-.001, .011, .004]),
            ("A", 7, [-.001, .03, -.1]), ("Z", 10, [-.001, -.01, .04])]):
        rows.append(dict(i=i, last=i+len(moves)-1, symbol=symbol, payer=True, offset=len(tape),
                         event=str(j), risk=2., price=100.))
        tape.extend((x, .5, 1.) for x in moves[:-1])
        tape.append((moves[-1], 0., 0.))
    return rows, np.array(tape)


@pytest.mark.parametrize("scale,fraction,limit", [(7, "4/8", .501), (20, "8/8", .501), (6, "5/8", .2)])
def test_each_exact_count_matches_all_subsets_with_ties_and_same_close_releases(scale, fraction, limit):
    rows, tape = book()
    original = {"0", "1", "5", "6"}
    best, proof = study.frontier(rows, tape, original, scale, fraction, limit)
    expected = {}
    for n in range(len(rows)+1):
        for selected in combinations(rows, n):
            nav, _, orders, _ = study.m.weights(selected, tape, 15, 2, scale, variant=fraction)
            if len(orders) == n and study.m.c.drawdown(nav)[0] < limit:
                count = len(original & {o["event"] for o in orders})
                expected[count] = max(expected.get(count, 0.), nav[-1])
    assert {k: v[0] for k, v in best.items()} == pytest.approx(expected)
    assert all(sum(rows[i]["event"] in original for i in v[2]) == k for k, v in best.items())
    assert proof["evaluated"] == sum(len(list(study.search.connected(rows, j))) for j in range(len(rows)))


def test_check_every_larger_count_and_do_not_treat_equal_as_success():
    best = {0: (180.,), 1: (105.,), 2: (94.,), 4: (100.,)}
    assert study.boundary(best, 5, 100.) == dict(retained=1, absent=4, original=5, higher=4,
                                                ends=[180., 105., 94., None, 100., None])
    with pytest.raises(ValueError):
        study.boundary(best, 5, 180.)
    assert study.boundary(best, 5, 99.)["higher"] is None


def test_reject_nonpayer_and_unrecognized_original():
    rows, tape = book()
    with pytest.raises(AssertionError):
        study.frontier(rows, tape, {"missing"}, 1, "8/8")
    rows[0]["payer"] = False
    with pytest.raises(AssertionError):
        study.frontier(rows, tape, {"0"}, 1, "8/8")
