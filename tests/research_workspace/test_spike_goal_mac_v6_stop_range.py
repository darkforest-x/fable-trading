import math

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_stop_range as study


@pytest.mark.parametrize("side,op,low,high", [(1, 99.95, 99., 99.95), (-1, 100.05, 100.05, 101.)])
def test_exact_allowance_is_accepted_but_one_ulp_beyond_is_not(side, op, low, high):
    row = study.evidence(side, 100., (op, low, high, op), 100.)
    assert row["gap"] and row["reached"] and row["better_than_range"] and not row["inside"]
    assert not row["beyond_slip"] and not row["gap_over_slip"]
    op = math.nextafter(op, -side*math.inf)
    row = study.evidence(side, 100., (op, op, op, op), 100.)
    assert row["beyond_slip"] and row["gap_over_slip"] and row["open_worse_than_fill_budget"]


def test_fill_at_open_after_gap_does_not_miss_budget_twice():
    row = study.evidence(1, 90., (90., 89., 94., 91.), 100.)
    assert row["gap_over_slip"] and row["at_open"] and not row["open_worse_than_fill_budget"]
    assert row["inside"] and not row["beyond_slip"]
    protection = study.evidence(-1, 101., (99., 97., 100., 99.))
    assert not protection["inside"] and not protection["better_than_range"] and "gap" not in protection
    with pytest.raises(ValueError):
        study.evidence(1, 100., (99., 99., 100., 101.))


def test_two_exits_are_one_parent_at_half_quantity_with_cost_checks():
    leg = dict(reason=1, fill=100., **study.evidence(1, 100., (97., 96., 98., 97.), 100.))
    records = {"a": dict(legs=[leg, leg])}
    ledger = dict(orders=[dict(event="a", units=2.)], components=dict(friction=.21, fees=.21))
    ref = dict(events=["a"], maker_n=0, entry=220., exits=200., maker_amount=0., maker_fee=0.)
    result = study.summarize(ledger, records, ref)
    assert result["large_gap"] == result["beyond_slip"] == dict(legs=2, parents=1, amount=200.)
    ledger["components"]["friction"] = .1
    with pytest.raises(AssertionError):
        study.summarize(ledger, records, ref)


def test_same_bar_protection_uses_exit_index_without_assuming_activation_at_open(monkeypatch):
    grid = np.arange(6)*study.m.o.FIVE
    archived = dict(legs=[dict(reason=4, j=3, part=0, maker=True),
                          dict(reason=5, j=3, part=1, maker=False, fill=100.)])
    ticket = dict(i=2, end_i=5, side=1, symbol="x", stop=91.)
    bars = np.array([[90., 80., 98., 87.], [101., 95., 111., 106.]])
    monkeypatch.setattr(study.prior, "inspect", lambda *args: archived)
    rows = study.inspect(ticket, {"x": (2, bars)}, grid, archived)["legs"]
    assert len(rows) == 1 and rows[0]["inside"] and rows[0]["same_bar"] and "gap" not in rows[0]
    archived["legs"][1]["reason"] = 0
    with pytest.raises(AssertionError):
        study.inspect(ticket, {"x": (2, bars)}, grid, archived)
