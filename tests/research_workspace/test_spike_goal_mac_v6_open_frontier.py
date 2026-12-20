from itertools import combinations

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_open_frontier as bound


def book():
    data = [("X", 1, [.001, -.191, .19, .01]), ("B", 2, [0., -.003, .003, .01]),
            ("X", 2, [0., .02]), ("C", 2, [0., .01, -.006]), ("D", 3, [0., .01]),
            ("X", 4, [-.001, .011, .001]), ("F", 7, [-.001, .06, -.05]),
            ("G", 10, [0., -.011, .024]), ("H", 14, [0., -.003])]
    rows, tape = [], []
    for j, (symbol, i, changes) in enumerate(data):
        rows.append(dict(event=str(j), i=i, last=i+len(changes)-1, symbol=symbol, price=100.,
                         risk=2., payer=True, offset=len(tape)))
        tape.extend((c, .5, 1.) for c in changes[:-1])
        tape.append((changes[-1], 0., 0.))
    return rows, np.array(tape)


def test_release_is_visible_at_same_close_but_not_a_separate_mark():
    rows, _ = book()
    choices = list(bound.connected(rows, 0))
    assert len(set(choices)) == len(choices)
    assert ((0, 1, 5), 6) in choices
    assert ((0, 5), 6) in choices
    assert not any(2 in path or 6 in path or {1, 3} <= set(path) for path, _ in choices)
    assert bound.pareto([(111., .75, (1,)), (110., 1., ()), (100., .9, ())]) == [
        (111., .75, (1,)), (110., 1., ())]


@pytest.mark.parametrize("scale,opening,limit", [(7, "4/8", .501), (19, "2/8", .501),
                                                 (7, "4/8", .15), (16, "3/8", .3)])
def test_dominance_and_piecewise_chains_match_all_independent_subsets(scale, opening, limit):
    rows, tape = book()
    feasible = {}
    for count in range(len(rows)+1):
        for subset in combinations(range(len(rows)), count):
            proposed = [rows[j] for j in subset]
            nav, _, orders, _ = bound.m.weights(proposed, tape, 17, 2, scale, variant=opening)
            if len(orders) == count and bound.m.c.drawdown(nav)[0] < limit:
                feasible[subset] = (nav[-1], nav[-1]/nav.max())
    (wealth, ratio, route), proof = bound.optimize(rows, tape, scale, opening, limit)
    assert feasible[route] == pytest.approx((wealth, ratio))
    assert wealth == pytest.approx(max(v[0] for v in feasible.values()))
    assert proof["evaluated"] == sum(len(list(bound.connected(rows, i))) for i in range(len(rows)))
    if scale == 19:
        assert proof["segments"]["budget"] > 0


def test_strict_dd_and_skip_all_and_no_implicit_payer_promotion():
    rows, _ = book()
    last = [dict(rows[-1], offset=0)]
    tape = np.array([[0., .5, 1.], [-.5, 0., 0.]])
    assert bound.segment(last, tape, (0,), 15, 1, "8/8", .5) == "drawdown"
    assert bound.optimize(last, tape, 1, "8/8")[0] == (1000., 1., ())
    with pytest.raises(AssertionError):
        bound.optimize([dict(last[0], payer=False)], tape, 1, "8/8")


def test_legacy_entry_and_second_loader_arguments_unchanged(tmp_path, monkeypatch):
    calls = []
    p = bound.prior
    monkeypatch.setattr(p, "generate", lambda *args: calls.append(args))
    p.main(tmp_path)
    p.main(tmp_path, True)
    assert calls == [(tmp_path/"okx26-mac-v6-second-frontier.json.gz", p.MODULE, [], [p.DIGEST]),
                     (tmp_path/"okx26-mac-v6-entry-frontier.json.gz", p.MODULE, ["--all-entries"],
                      [p.DIGEST, p.ALL_SHA, p.SECOND_SHA])]
