"""Use frozen in-memory inputs to test prior-calendar replay boundaries."""

from types import SimpleNamespace

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import m1d_rewind as m
from yoyo.research_workspace.spike_goal import m1d_rewind_data as data


def test_only_identical_minutes_can_be_collapsed():
    rows = np.array([[0, 9], [0, 9], [0, 9], [60000, 10]], float)
    assert data.unique_minutes(rows).tolist() == [[0.0, 9.0], [60000.0, 10.0]]
    rows[1, 1] = 8.0
    with pytest.raises(AssertionError):
        data.unique_minutes(rows)


def test_confirmed_room_never_uses_fill_price_or_peak():
    r = {"low": 10.0, "close": 11.0, "stop": 12.0, "entry": 10.2, "tp": 1000.0}
    assert m.accepts(r)
    assert m.accepts(dict(r, entry=999.0, tp=-10.0))
    assert not m.accepts(dict(r, close=10.99))
    for delta in [-0.1, 0.0, 0.1]:
        price = 11.0 + delta
        facts = [
            11.0,
            price,
            11.0,
            9.0,
            9.0,
            8.0,
            9.0,
            10.0,
            11.0,
            11.0,
            12.0,
            12.0,
            10.0,
            12.0,
        ]
        assert m.accepts(dict(r, close=price)) == m.rule.condition(
            *facts, m.rule.RULES.index("far_room")
        )


def test_frozen_adapter_requires_half_open_and_contiguous_bars():
    class Prefix:
        # Globals are supplied to a private copy of this function.
        def __init__(self, s):
            with connect(None, s) as db:
                self.rows = _read(db, s, "5m", data.o.FIVE, 0, data.o.FIVE)

    x = np.array(
        [[0.0, 1.0, 1.0, 1.0, 1.0, 1.0], [data.o.FIVE, 2.0, 2.0, 2.0, 2.0, 2.0]]
    )
    fw = SimpleNamespace(Prefix=Prefix, week_window=None)
    mem = m.memory(fw, {("X", "5m"): (x, "test")})
    assert mem.Prefix("X").rows == [(0, 1.0, 1.0, 1.0, 1.0, 1.0)]
    x[0, 0] = 1
    with pytest.raises(AssertionError):
        mem.Prefix("X")


def test_no_silent_repair_or_volume_change_in_public_data():
    x = np.array([[0.0, 1.0, 1.0, 1.0, 1.0, 1.0000000001]])
    base = {1: (x, "data/example"), 2: (x, "public")}
    out = m.normalized(base)
    assert out[1][0][0, 5] == 1.0 and out[2][0][0, 5] == x[0, 5] != 1.0
    x[0, 5] = 1.0000003
    with pytest.raises(AssertionError):
        m.normalized(base)


def test_gate_requires_profit_and_matched_advantage():
    acct = {
        "all": {"win": 13, "trades": 20, "end": 1010.0, "max_dd": 0.07},
        "matched": {"end": 1010.0},
        "random1": {"end": 1002.0},
        "random2": {"end": 1016.0},
    }
    assert not m.passes(acct)
    acct["all"]["win"] = 14
    assert m.passes(acct)
    acct["random1"]["end"] = 1004.0
    assert not m.passes(acct)


connect = None
_read = None


def test_stability_keeps_disjoint_year_and_exploratory_months_apart():
    first = {"end": 980.0, "win": 7, "trades": 10}
    entry = {
        "end": 1040.0,
        "win": 10,
        "trades": 17,
        "symbol_net": {"a": 20.0},
        "weekly_net": {"w": 10.0},
    }
    full = {
        "end": 1024.0,
        "net": 24.0,
        "win": 20,
        "trades": 28,
        "monthly": {str(k): 1.0 for k in range(24)},
    }
    result = m.stability(
        {"far_room": {"accounts": {"all": first}}},
        {
            "combined": {"far_room": {"all": full}},
            "validation": {"far_room": {"all": entry}},
        },
    )["far_room"]["all"]
    assert result["prior_and_validation_n"] == 27
    assert result["historical_rolling_six_positive"] == 19
    assert result["five_half_years_end"] == pytest.approx(1003.52)
