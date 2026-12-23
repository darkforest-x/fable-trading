"""Check weighted native-leg allocation against the original funded ledger."""

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import capital
from yoyo.research_workspace.spike_goal import m1_exit_allocation as allocation


def leg(j, net, *, weight=None, gross=None, fees=0.0, friction=0.0, funding=0.0):
    value = {
        "j": j, "net": net, "gross": net if gross is None else gross,
        "fees": fees, "friction": friction, "funding": funding,
    }
    if weight is not None:
        value["weight"] = weight
    return value


def ticket(event, symbol, i, last, legs, *, score=50, side=1, price=100.0, risk=10.0):
    weights = [part.get("weight", 0.5) for part in legs]
    return {
        "event": event, "symbol": symbol, "i": i, "last": last, "score": score,
        "side": side, "price": price, "risk": risk, "model": "M1-A",
        "net_r": sum(weight * part["net"] for weight, part in zip(weights, legs)),
        "legs": legs,
    }


def assert_full_result_equal(left, right):
    assert left.keys() == right.keys()
    for key in left:
        if isinstance(left[key], np.ndarray):
            np.testing.assert_array_equal(left[key], right[key])
        else:
            assert left[key] == right[key], key


def test_default_and_equal_weights_match_capital_allocate_in_every_field():
    grid = np.arange(8)
    market = {symbol: (np.full(8, 100.0), np.zeros(8)) for symbol in "XYZ"}
    rows = [
        ticket("A", "X", 1, 4, [leg(2, 1.0), leg(4, -1.0)]),
        ticket("B", "Y", 1, 4, [leg(3, 0.4, weight=0.5), leg(4, 0.2, weight=0.5)], score=40),
        ticket("C", "Z", 2, 5, [leg(5, 1.0), leg(5, 1.0)]),
        ticket("D", "X", 4, 6, [leg(5, -0.5), leg(6, 0.5)]),
    ]

    expected = capital.allocate(rows, market, grid, sample_at=slice(None))
    actual = allocation.allocate(rows, market, grid, sample_at=slice(None))

    assert_full_result_equal(actual, expected)


def _funded_leg(i, j, weight, net, *, price, rates, risk=10.0, exit_price=100.0):
    fees = (100.0 * capital.TAKER + exit_price * capital.TAKER) / risk
    friction = capital.SLIP * (100.0 + exit_price) / risk
    funding = sum(price[k] * rates[k] for k in range(i + 1, j + 1)) / risk
    return leg(j, net, weight=weight,
               gross=net + fees + friction + funding,
               fees=fees, friction=friction, funding=funding)


def test_weighted_marks_costs_resizing_release_and_capacity():
    grid = np.arange(8)
    x_price = np.array([100.0, 100.0, 110.0, 90.0, 100.0, 105.0, 100.0, 100.0])
    x_rate = np.array([0.0, 0.001, 0.002, 0.003, 0.004, 0.0, 0.0, 0.0])
    market = {
        "X": (x_price, x_rate),
        "Y": (np.full(8, 100.0), np.zeros(8)),
        "Z": (np.full(8, 100.0), np.zeros(8)),
    }
    first_legs = [
        _funded_leg(1, 3, 0.8, 2.0, price=x_price, rates=x_rate, exit_price=90.0),
        _funded_leg(1, 4, 0.2, -1.0, price=x_price, rates=x_rate),
    ]
    rows = [
        ticket("weighted", "X", 1, 4, first_legs, score=90),
        ticket("other_slot", "Y", 1, 4, [leg(3, 0.0), leg(4, 0.0)], score=80),
        ticket("capacity_skip", "Z", 2, 5, [leg(5, 1.0), leg(5, 1.0)]),
        ticket("busy_skip", "X", 2, 5, [leg(5, 1.0), leg(5, 1.0)], score=100),
        ticket(
            "released", "X", 4, 6,
            [
                _funded_leg(4, 5, 0.25, 1.0, price=x_price, rates=x_rate, exit_price=104.0),
                _funded_leg(4, 6, 0.75, 2.0, price=x_price, rates=x_rate),
            ],
        ),
    ]

    result = allocation.allocate(rows, market, grid, sample_at=slice(None))

    assert [item["event"] for item in result["accepted"]] == ["weighted", "other_slot", "released"]
    assert result["skips"] == [["busy_skip", "busy"], ["capacity_skip", "capacity"]]
    assert result["accepted"][-1]["equity"] == pytest.approx(1014.0)
    assert result["accepted"][-1]["units"] == pytest.approx(1.014)
    assert result["components"]["gross"] == pytest.approx(
        10.0 * (0.8 * first_legs[0]["gross"] + 0.2 * first_legs[1]["gross"])
        + 10.14 * (0.25 * rows[-1]["legs"][0]["gross"] + 0.75 * rows[-1]["legs"][1]["gross"])
    )
    for key in ("fees", "friction", "funding", "net"):
        expected = 10.0 * sum(part["weight"] * part[key] for part in first_legs)
        expected += 10.14 * sum(part["weight"] * part[key] for part in rows[-1]["legs"])
        assert result["components"][key] == pytest.approx(expected)
    assert result["components"]["funding"] > 0
    assert result["end"] == pytest.approx(1014.0 + 10.14 * 1.75)

    path = result["sampled_equity"]
    other_units = result["accepted"][1]["units"]
    exposure = np.array([
        0.0, 100.0 + 100.0 * other_units, 110.0 + 100.0 * other_units,
        18.0 + 100.0 * other_units, 101.4, 0.75 * 1.014 * 105.0, 0.0, 0.0,
    ])
    assert result["maximum_exposure"] == pytest.approx(np.max(exposure / path))
    assert path[2] != pytest.approx(path[1])


@pytest.mark.parametrize(
    "parts, net_r",
    [
        ([leg(2, 1.0, weight=0.0), leg(3, 1.0, weight=1.0)], 1.0),
        ([leg(2, 1.0, weight=0.6), leg(3, 1.0, weight=0.5)], 1.0),
        ([leg(2, 1.0, weight=0.8), leg(3, 1.0, weight=0.2)], 1.0 + 1e-4),
    ],
)
def test_invalid_weights_and_parent_net_r_are_rejected(parts, net_r):
    row = ticket("bad", "X", 1, 3, parts)
    row["net_r"] = net_r

    with pytest.raises(ValueError):
        allocation.allocate([row], {"X": (np.full(5, 100.0), np.zeros(5))}, np.arange(5))
