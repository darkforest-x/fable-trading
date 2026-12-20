from copy import deepcopy

import pytest

from yoyo.research_workspace.spike_goal import mac_v6_joint_fills as study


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
