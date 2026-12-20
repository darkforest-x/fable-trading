import pytest

from yoyo.research_workspace.spike_goal import mac_v6_runner_order as study


@pytest.mark.parametrize("side", [-1, 1])
def test_separate_held_second_and_recorded_outcomes(side):
    def price(x):
        return 100.+side*x

    def classify(outcome, worst=0., best=11., second=14., close=6., first=10.):
        bar = [price(1.), min(price(worst), price(best)), max(price(worst), price(best)), price(close)]
        return study.classify(side, price(first), price(second), price(-5.), price(2.), .1, bar, outcome)[0]

    assert classify("held") == "possible"
    assert classify("expiry") == "possible"
    assert classify("second", best=16., close=0.) == "possible"
    assert classify("protected") == "recorded"
    assert classify("second", second=10.) == "equal"
    assert classify("held", worst=-5.) == "initial_overlap"
    assert classify("held", first=2.1) == "activation_uncertain"
    assert classify("held", worst=1., close=4., first=1.5) == "activation_uncertain"
    with pytest.raises(ValueError, match="Invalid bar"):
        classify("held", worst=2., close=4., first=1.5)


def test_research_tick_and_fee_direction_do_not_use_actual_exchange_step():
    assert study.protection("ETH-USDT-SWAP", 100., 1) == (1.e-7, 100.1000501)
    assert study.protection("ETH-USDT-SWAP", 100., -1) == (1.e-7, 99.9000499)
    assert study.protection("PEPE-USDT-SWAP", .000001, 1) == (1.e-10, .0000010011)
    with pytest.raises(ValueError):
        study.protection("X", 100., 0)


def test_existing_protection_and_new_review_amounts_cannot_overlap():
    orders = [dict(event=e, units=2., net=1.) for e in "abc"]
    ledger = dict(orders=orders, trades=3, insolvent=False, components=dict(net=3.))
    records = {k: dict(classification=v, outcome="held", alternative=False, runner_fill=100.)
               for k, v in zip("abc", ["recorded", "possible", "equal"])}
    result = study.positions(ledger, records, dict(amounts={"a": 100.}))
    assert result["amounts"] == {"b": 100.} and result["nominal"] == 100.
    with pytest.raises(AssertionError):
        study.positions(ledger, records, dict(amounts={}))
