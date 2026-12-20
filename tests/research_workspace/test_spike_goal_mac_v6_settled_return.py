import json
import subprocess

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_settled_return as study


def test_zero_is_a_real_settlement_and_shared_tick_must_match():
    items = [[10, 0.], [20, .01], [30, -.01]]
    old = [[5, -.1], [10, 0.]]
    assert study.ticks(items, old, 10, 20) == [(5, -.1), (10, 0.), (20, .01)]
    with pytest.raises(ValueError):
        study.ticks(items, [[5, -.1], [10, .1]], 10, 20)
    with pytest.raises(ValueError):
        study.ticks(items+[items[-1]], [], 10, 30)


@pytest.mark.parametrize("cut,stamp", [(20, 20), (21, 21), (21, 30)])
def test_settlement_must_be_strictly_prior(cut, stamp):
    with pytest.raises(ValueError):
        study.message(cut, 1, [(10, 0.), (stamp, .01)], np.array([10, 20]), [100., 110.])


def test_missing_close_and_unclipped_input_are_rejected():
    for times in ([10, 19], [10, 20, 30]):
        with pytest.raises(ValueError):
            study.message(30, 1, [(10, 0.), (20, .01)], np.array(times), [100.]*len(times))


def test_net_is_signed_and_strict_and_does_not_double_debit(tmp_path):
    exe = study.build(tmp_path)
    requests = [study.message(30, s, [(10, .15), (20, rate)], np.array([10, 20]), [x, 100.])
                for s, x, rate in ((1, 99., .01), (1, 98., .01), (-1, 101., -.01),
                                    (-1, 102., -.01), (-1, 100., .01), (1, 100., -.01))]
    expected = [False, True, False, True, True, True]
    assert [study.decision(r)["keep"] for r in requests] == expected
    assert json.loads(subprocess.check_output([exe], input=json.dumps(requests).encode())) == expected


def test_same_close_and_later_ticks_cannot_change_an_earlier_decision(tmp_path):
    exe = study.build(tmp_path)
    rec = dict(k=dict(symbol="A", payer=True, side=1, time=302910, i=292))
    label = dict(k=dict(symbol="A", signal=2910, settlement=2900, side=1, rate=.01, keep=True))
    grid = np.arange(310)*10
    prices, rates = np.full(310, 100.), np.zeros(310)
    prices[289], rates[290] = 98., .01
    data = dict(A=(prices, rates))
    def run(value):
        ticks = [[2890, 0.], [2900, .01], [2910, value], [2920, .03]]
        return study.screen(rec, label, data, grid, {"A": dict(ticks=ticks)}, {}, exe)
    old = run(-.1)
    prices[291:] = 1.
    assert old == run(.1) and old["k"]["keep"]
