import math

import pytest

from yoyo.research_workspace.spike_goal import mac_v6_mix as study


def test_composition_change_uses_each_sides_full_event_count():
    left = {"A": [2.0, 2.0], "B": [-1.0]}
    right = {"A": [2.0], "C": [5.0, 5.0]}

    result = study.decompose(left, right)

    assert result["left"] == pytest.approx(1.0)
    assert result["right"] == pytest.approx(4.0)
    assert result["delta"] == pytest.approx(3.0)
    assert result["within"] == pytest.approx(0.0)
    assert result["mix"] == pytest.approx(-2.0 / 3.0)
    assert result["exit"] == pytest.approx(1.0 / 3.0)
    assert result["enter"] == pytest.approx(10.0 / 3.0)
    assert result["within"] + result["mix"] + result["exit"] + result["enter"] == pytest.approx(
        result["delta"]
    )


def test_swapping_sides_reverses_delta_and_decomposition_direction():
    left = {"A": [2.0, 2.0], "B": [-1.0]}
    right = {"A": [2.0], "C": [5.0, 5.0]}

    forward = study.decompose(left, right)
    reverse = study.decompose(right, left)

    assert reverse["left"] == pytest.approx(forward["right"])
    assert reverse["right"] == pytest.approx(forward["left"])
    assert reverse["delta"] == pytest.approx(-forward["delta"])
    assert reverse["within"] == pytest.approx(-forward["within"])
    assert reverse["mix"] == pytest.approx(-forward["mix"])
    assert reverse["exit"] == pytest.approx(-forward["enter"])
    assert reverse["enter"] == pytest.approx(-forward["exit"])


def test_pure_within_unit_change_has_no_mix_or_entry_exit_component():
    left = {"A": [1.0, 1.0], "B": [4.0]}
    right = {"A": [3.0, 3.0], "B": [4.0]}

    result = study.decompose(left, right)

    assert result["delta"] == pytest.approx(4.0 / 3.0)
    assert result["within"] == pytest.approx(4.0 / 3.0)
    assert result["mix"] == pytest.approx(0.0)
    assert result["exit"] == pytest.approx(0.0)
    assert result["enter"] == pytest.approx(0.0)


def test_disjoint_units_are_fully_attributed_to_exit_and_enter():
    result = study.decompose({"A": [1.0, 1.0]}, {"B": [-2.0]})

    assert result["left"] == pytest.approx(1.0)
    assert result["right"] == pytest.approx(-2.0)
    assert result["delta"] == pytest.approx(-3.0)
    assert result["within"] == pytest.approx(0.0)
    assert result["mix"] == pytest.approx(0.0)
    assert result["exit"] == pytest.approx(-1.0)
    assert result["enter"] == pytest.approx(-2.0)


@pytest.mark.parametrize(
    "left,right",
    [
        ({}, {"A": [1.0]}),
        ({"A": [1.0]}, {}),
        ({"A": []}, {"A": [1.0]}),
        ({"A": [1.0]}, {"A": []}),
    ],
)
def test_empty_input_or_unit_is_rejected(left, right):
    with pytest.raises(ValueError):
        study.decompose(left, right)


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
@pytest.mark.parametrize("side", ["left", "right"])
def test_non_finite_event_value_is_rejected(value, side):
    left = {"A": [1.0]}
    right = {"A": [2.0]}
    (left if side == "left" else right)["A"] = [value]

    with pytest.raises(ValueError):
        study.decompose(left, right)


def test_source_week_not_shifted_control_week_and_cell_uses_subtype_and_side():
    # 2026-06-07 23:55 UTC is Sunday. The delayed quote is on Monday.
    t = 1780876500000
    def leg(gross, time):
        return dict(gross=gross, fees=0.25, friction=0.25, funding=0, net=gross-0.5, time=time)
    row = dict(payer=True, side=-1, symbol="ETH", model="M1-B", signal=t,
               matched=leg(3, t+300000), random1=leg(0, t-86400000), random2=leg(2, t+86400000))
    result = study.record(row)
    assert result["week"] == "2026-06-01"
    assert result["values"]["excess"] == 2
    for change in (dict(side=1), dict(model="M1-C"), dict(symbol="BTC")):
        assert study.record(dict(row, **change))["cell"] != result["cell"]


def test_deleting_whole_contract_includes_both_periods_and_both_shifted_clocks():
    def plan(coin, week, amount):
        return dict(symbol=coin, cell=coin+"/M1-C/1", week=week,
                    values=dict(matched=amount, random1=1, random2=3, excess=amount-2))
    left = {"a": plan("A", "w1", -20), "b": plan("B", "w2", 1)}
    right = {"c": plan("A", "w3", 10), "d": plan("B", "w4", 4)}
    result = study.sensitivity(left, right)
    assert result["symbol"]["A"]["excess"]["within"] == 3
    assert result["week"]["w1"]["coverage"]["shared"] == 1
    assert result["week"]["w1"]["matched"]["enter"] == 5
    assert result["week"]["w1"]["excess"]["enter"] == 4
