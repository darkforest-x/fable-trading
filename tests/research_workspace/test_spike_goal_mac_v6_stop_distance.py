import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_stop_distance as study


def test_exit_distance_includes_only_the_unpaid_side_of_friction():
    assert study.distance(1, 102, 100, 3) == pytest.approx(6.3)
    assert study.distance(-1, 98, 100, 3) == pytest.approx(6.3)
    with pytest.raises(ValueError):
        study.distance(0, 99, 100, 3)


def test_first_half_releases_before_a_simultaneous_admission_and_final_closes_are_flat():
    orders = [dict(event="a", units=4, i=1), dict(event="b", units=2, i=2)]
    legs = [dict(key="a/1", j=3, reason=5), dict(key="a/0", j=2, reason=4)]
    t = dict(symbol="x", i=1, price=100, side=1, risk=4, stop=96, legs=legs, last=3)
    u = dict(symbol="y", i=2, price=95, side=-1, risk=6, stop=101,
             legs=[dict(key="b/"+s, j=4, reason=1) for s in "01"], last=4)
    market = dict(x=(np.array([100, 100, 105, 101, 102]),), y=(np.array([91, 93, 95, 92, 101]),))
    lookup = dict(a=t, b=u)
    entries, amounts, counts, runners = study.exposures(orders, lookup, market, 5)
    assert entries == {1: ["a"], 2: ["b"]}
    assert counts.tolist() == [0, 2, 3, 2, 0] and runners.tolist() == [0, 0, 1, 0, 0]
    assert amounts[2] == pytest.approx(2*(9+.096)+2*(6+.101))
    points = study.snapshots(orders, lookup, market, np.arange(5), set(range(5)), amounts, counts, runners)
    assert points[2]["a"]["units"] == 2 and points[2]["a"]["stop"] == 96
    assert points[4] == {}


def test_first_failure_can_be_due_to_a_higher_peak_after_the_last_entry():
    nav = np.array([100., 99., 180., 85., 140.])
    totals = np.array([0., 18., 99., 0., 0.])
    trace, _, _ = study.trace(nav, {1: ["a"], 3: ["b"]}, totals, np.array([0, 2, 2, 2, 0]), .5)
    assert trace["last"] == 1 and trace["breach"] == 3 and trace["simultaneous"] == ["b"]
    assert trace["first_warning"] == 2 and not trace["last_warning"] and trace["needs_new_peak"]
    assert trace["entry_margin"] == 31 and trace["later_difference"] == 4
    assert trace["floor_increase"] == 40 and trace["final_margin"] == -5


def test_tie_fails_strict_limit_and_a_warning_can_clear_without_a_failure():
    nav = np.array([100., 95., 50.])
    params = ({1: ["a"]}, np.array([0., 45., 0.]), np.array([0, 2, 0]))
    row = study.trace(nav, *params, .5)[0]
    assert row["breach"] == 2 and row["last_warning"] and row["first_entry_warning"] == 1
    nav[-1] = 95
    safe = study.trace(nav, *params, .5)[0]
    assert safe["breach"] is None and safe["warned_entries"] == 1
