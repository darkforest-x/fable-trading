from copy import deepcopy
from decimal import Decimal, ROUND_HALF_UP

import pytest

from yoyo.research_workspace.spike_goal import mac_v6_joint_fills as study


def rounded(price, quantity, rate, precision):
    value = Decimal(str(price))*quantity*Decimal(str(rate))
    return float(value.quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP))


def test_commission_is_rounded_at_native_size_before_scaling_both_legs():
    price, stop = .28061, .27847
    risk, qty = price-stop, 3563
    a = rounded(price, qty, .0005, 7)
    b = rounded(stop, qty, .0005, 7)
    c = rounded(.3, qty, .0002, 7)
    ticket = dict(event="x", side=1, symbol="TRX-USDT-SWAP", stop=stop, price=price, legs=[
        dict(key="x/1", exit_price=stop, reason=1, fees=(a+b)/(qty*risk)),
        dict(key="x/0", exit_price=.3, reason=4, fees=(a+c)/(qty*risk))])
    actual = study.reference(ticket, rounded)["1"]
    assert actual["quantity"] == qty and actual["exits"] == [c, b]
    assert actual["ratios"][1]*risk != (price+stop)*.0005
    ticket["legs"][0]["fees"] += 1.e-11
    with pytest.raises(AssertionError):
        study.reference(ticket, rounded)


def test_scaled_btc_risk_uses_exact_tick_difference():
    ticket = dict(event="y", side=1, symbol="BTC-USDT-SWAP", price=76970.2, stop=76245.46,
                  legs=[dict(key="y/"+str(i), exit_price=76245.46, reason=1, fees=.10570388001214229)
                        for i in (0, 1)])
    result = study.reference(ticket, rounded)
    assert result["10000000"]["risk"] == 7247400000
    assert all(r["quantity"] == 1 for r in result.values())


def test_registered_case_requires_both_legs_and_identical_price_levels():
    info = dict(symbol="ETH", side=1, legs=[dict(reason=4, time=10, target=100.),
                                            dict(reason=5, time=10, target=101., fill=95.)])
    observed = dict(symbol="ETH", side=1, time=10, targets=[100., 101.], protected_fill=95.)
    assert study.protected(info, observed)
    for change in (dict(side=-1), dict(time=11), dict(targets=[100., 102.]), dict(protected_fill=94.)):
        assert not study.protected(info, dict(observed, **change))
    delayed = deepcopy(info)
    delayed["legs"][1]["time"] += 1
    assert not study.protected(delayed, observed)


def test_cannot_join_native_quote_by_event_alone():
    ticket = dict(time=10, stop=98., targets=[101., 103.], model="M2-A", score=100)
    order = dict(symbol="ETH", side=1, entry=100.)
    record = dict(quote=10, price=100., levels=[98., 101., 103.],
                  row=dict(symbol="ETH", side=1, model="M2-A", score=100))
    study.check_entry(order, record, ticket)
    for change in (dict(quote=11), dict(price=101.), dict(levels=[97., 101., 103.])):
        with pytest.raises(AssertionError):
            study.check_entry(order, dict(record, **change), ticket)
