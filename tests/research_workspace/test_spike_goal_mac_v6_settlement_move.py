import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_settlement_move as study


def observation(side=1, at=10, last=101., first=100.):
    row = dict(settlement=at, signal=30, side=side)
    return study.observe(row, np.array([first, 99., last]), np.array([10, 20, 30]))


def test_only_strict_movement_at_the_confirmed_close_passes():
    assert observation()["keep"]
    assert not observation(side=-1)["keep"]
    assert observation(side=-1, last=99.)["keep"]
    assert not observation(last=100.)["keep"]
    assert not observation(at=0)["keep"]
    assert not observation(first=np.nan)["keep"]
    assert not observation(last=np.inf)["keep"]


def test_bad_contract_or_clock_fails_closed():
    for args in (dict(side=0), dict(at=30), dict(at=15), dict(at=40)):
        with pytest.raises(ValueError):
            observation(**args)
    with pytest.raises(ValueError):
        study.observe(dict(settlement=10, signal=20, side=1), [10., 20., 30.], np.array([10, 20, 30]))


def test_swift_and_python_see_no_delayed_quote_or_unsettled_rate(tmp_path):
    exe = study.build(tmp_path)
    grid = np.array([10, 20, 30])
    prices, rates = np.array([50., 51., 3.]), np.array([.002, -.01, .03])
    row = dict(signal=20, settlement=10, symbol="s", rate=.002, side=1)
    proof = {"l": row, "s": dict(row, side=-1), "other": None}
    def run():
        return study.screen(proof, {"l", "s"}, {"s": (prices, rates)}, grid, exe)
    original = run()
    assert original["l"]["keep"] and not original["s"]["keep"]
    prices[-1], rates[1:] = 5000., 1.
    assert run() == original
    prices[0] = np.nan
    assert not any(d["keep"] for d in run().values())
