import itertools

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_second_ceiling as bound


def fixture():
    rows, path = [], []
    for name, i, end, pnl, paid in (("a", 1, 3, .01, True), ("b", 2, 5, -.01, True),
                                    ("v", 2, 6, .05, True), ("c", 3, 5, .02, True),
                                    ("d", 5, 8, -.01, True), ("e", 5, 6, -.02, True),
                                    ("f", 6, 9, .01, False), ("g", 8, 9, .01, True)):
        rows.append(dict(event=name, symbol=name, score=1, price=100., risk=2., i=i, last=end,
                         payer=paid, offset=len(path), pnl=dict(gross=pnl*100, fees=0.,
                                                             friction=0., funding=0., net=pnl*100)))
        if paid:
            path.extend([[0., .5, 1.]]*(end-i))
            path.append([pnl, 0., 0.])
    return rows, np.asarray(path)


def test_components_match_full_exhaustive_search_even_with_forced_first_and_virtual():
    rows, tape = fixture()
    nav, _, fills, _ = bound.run(rows, tape, 10)
    ref = dict(trades=len(fills), end=nav[-1], max_dd=bound.m.c.drawdown(nav)[0])
    record, curves = bound.ceiling(rows, tape, np.arange(10), ref)
    assert [b["events"] for b in record["components"]] == [["a", "b", "c"], ["d", "e"], ["g"]]
    assert record["masks"] == 7 and record["components"][0]["outcomes"] == 3
    # Losing B keeps C at full size. Dropping B cuts C's gain by more than B loses.
    assert record["skipped"] == ["e"]
    assert record["components"][0]["terminal"] == pytest.approx(1.1099)
    values = []
    for flags in itertools.product((False, True), repeat=len(rows)):
        gate = {r["event"]: f for r, f in zip(rows, flags)}
        value, _, accepted, status = bound.run(rows, tape, 10, gate)
        assert status["v"] == "capacity" and status["f"] == "virtual"
        assert {"a", "d", "g"} <= {v["event"] for v in accepted}
        values.append(value[-1])
    assert record["upper"] == pytest.approx(max(values))
    np.testing.assert_allclose([curves[0][-1], curves[1][-1]], [nav[-1], max(values)])


def test_budget_exhaustion_cannot_be_silently_treated_as_a_reservation():
    rows, tape = fixture()
    tape[1, 0] = -.23
    with pytest.raises(AssertionError):
        bound.enumerate_block(rows[:2], tape)


def test_all_entries_matches_every_subset_without_opening_reserved_opportunities():
    rows, tape = fixture()
    nav, _, fills, _ = bound.run(rows, tape, 10)
    ref = dict(trades=len(fills), end=nav[-1], max_dd=bound.m.c.drawdown(nav)[0])
    record, _ = bound.ceiling(rows, tape, np.arange(10), ref, all_entries=True)
    assert record["masks"] == 14 and record["components"][0]["outcomes"] == 8
    assert record["skipped"] == ["d", "e"]
    for block in record["components"]:
        assert block["factors"][0] == 1.
    outcomes = []
    for flags in itertools.product((False, True), repeat=len(rows)):
        shadow = [dict(r, payer=r["payer"] and allow) for r, allow in zip(rows, flags)]
        value, _, _, states = bound.run(shadow, tape, 10)
        assert states["v"] == "capacity" and states["f"] == "virtual"
        outcomes.append(value[-1])
    assert record["upper"] == pytest.approx(max(outcomes))
