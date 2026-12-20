from itertools import product

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_second_frontier as bound


def parts(blocks):
    return [dict(choices=[bound.profile(np.array(row, dtype=float)) for row in group]) for group in blocks]


def brute(blocks, limit):
    acceptable = {}
    for path in product(*(range(len(block)) for block in blocks)):
        curve = [1000.]
        for block, j in zip(blocks, path):
            start = curve[-1]
            curve.extend(start*x/1000 for x in block[j][1:])
        if bound.m.c.drawdown(np.array(curve))[0] < limit:
            acceptable[path] = curve[-1]
    return acceptable


def test_preserve_wealth_ratio_tradeoff_and_ignore_the_local_winner():
    # The higher local terminal value would carry a peak of 2000 into the next trough of 960.
    blocks = [[[1000, 2000, 1200], [1000, 1100]], [[1000, 800, 1500]]]
    best, widths = bound.join(parts(blocks))
    assert widths == [2, 1]
    assert best == (1650., 1., (1, 0))
    assert brute(blocks, bound.LIMIT) == {(1, 0): 1650.}


def test_strict_boundary_and_combined_global_drawdown():
    assert bound.join(parts([[[1000, 499, 2000]]]))[0] is None
    assert bound.join(parts([[[1000, 500, 2000]]]))[0][0] == 2000
    assert bound.join(parts([[[1000, 800]], [[1000, 600]]])) == (None, [1, 0])
    assert bound.join(parts([[[1000, 800]], [[1000, 625]]]), .5)[0] is None


@pytest.mark.parametrize("limit", [.13, .3, .501, .7])
def test_join_matches_full_path_enumeration(limit):
    blocks = [[[1000, 1200, 1040], [1000, 2000, 1350], [1000, 1020]],
              [[1000, 750, 1500], [1000, 900, 1250], [1000, 920]],
              [[1000, 600, 1100], [1000, 1120, 1040], [1000, 700, 1400]],
              [[1000, 800, 1100], [1000, 1250, 800], [1000, 510, 1400]]]
    for prefix in range(1, len(blocks)+1):
        exact = brute(blocks[:prefix], limit)
        best, _ = bound.join(parts(blocks[:prefix]), limit)
        if exact:
            assert best[0] == pytest.approx(max(exact.values()))
            assert exact[best[2]] == pytest.approx(best[0])
        else:
            assert best is None


def test_same_timestamp_exit_and_reentry_share_a_block():
    rows = [dict(i=i, last=j) for i, j in [(1, 3), (2, 4), (4, 7), (8, 9)]]
    assert list(bound.split(rows)) == [(0, 3), (3, 4)]


def test_contingent_branches_include_budget_refusal_and_forced_flat_entry():
    rows = [dict(event=k, symbol=k, i=i, last=z, score=60, payer=True, price=100., risk=2., offset=off)
            for k, i, z, off in [("a", 1, 4, 0), ("b", 2, 5, 4), ("c", 3, 4, 8), ("d", 4, 5, 10)]]
    tape = np.array([[.001, .5, 1.], [-.191, .5, 1.], [.19, .5, 1.], [0., 0., 0.],
                     [0., .5, 1.], [0., .5, 1.], [0., 0., 0.], [0., 0., 0.],
                     [0., .5, 1.], [0., 0., 0.], [0., .5, 1.], [0., 0., 0.]])
    choices = bound.choices(rows, tape, 19, "2/8", 1.)
    assert {p["veto"]: (p["funded"], p["budget"]) for p in choices} == {
        (): (3, 1), (1,): (2, 0), (2,): (2, 1)}
    for masks in product([False, True], repeat=len(rows)):
        gate = dict(zip("abcd", masks))
        nav, _, fills, states = bound.m.weights(rows, tape, 6, 2, 19, variant="2/8", second_eligible=gate)
        veto = tuple(i for i, k in enumerate("abcd") if states[k] == "virtual")
        option, = [v for v in choices if v["veto"] == veto]
        assert option["funded"] == len(fills) and option["end"] == pytest.approx(nav[-1]/1000)
        assert states["d"] == "funded"

    expanded = bound.choices(rows, tape, 19, "2/8", 1., all_entries=True)
    expected = {}
    for masks in product([False, True], repeat=len(rows)):
        quotes = [dict(t, payer=allowed) for t, allowed in zip(rows, masks)]
        nav, _, fills, states = bound.m.weights(quotes, tape, 6, 2, 19, variant="2/8")
        veto = tuple(i for i, k in enumerate("abcd") if states[k] == "virtual")
        expected[veto] = (len(fills), nav[-1]/1000)
    assert len(expanded) == len(expected) > len(choices)
    for branch in expanded:
        assert expected[branch["veto"]] == pytest.approx((branch["funded"], branch["end"]))


def test_vetoed_first_still_reserves_its_seat_and_does_not_promote_receivers():
    rows = [dict(event=k, symbol=k, i=i, last=4, score=60, payer=paid, price=100., risk=2., offset=0)
            for k, i, paid in [("a", 1, True), ("b", 2, False), ("c", 3, True)]]
    tape = np.array([[0., .5, 1.], [0., .5, 1.], [0., .5, 1.], [-.01, 0., 0.]])
    choices = bound.choices(rows, tape, 7, "4/8", 1., all_entries=True)
    assert [v["veto"] for v in choices] == [(), (0,)]
    assert [v["funded"] for v in choices] == [1, 0]
    assert choices[1]["end"] == 1.
    assert len(bound.choices(rows, tape, 7, "4/8", 1.)) == 1
    assert rows[0]["payer"] and not rows[1]["payer"]
