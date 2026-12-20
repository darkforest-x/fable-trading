import pytest

from yoyo.research_workspace.spike_goal import mac_v6_prior_payers as study


def result(end, wick, base=1000.):
    best = dict(end=end, max_dd=.2, insolvent=False, intrabar=dict(wick_dd=wick),
                passed=end > 100000., stress_passed=end > 100000. and wick < .501)
    return dict(base_dd=.25, base_end=base, bounded=best)


def test_authorized_two_seat_panel_keeps_all_original_fraction_keys():
    keys = study.keys()
    assert len(set(keys)) == len(keys) == 160
    assert set(keys) == {f"{n}/8@2x{s}" for s in range(1, 21) for n in range(1, 9)}


def test_strict_witness_boundaries_and_separate_realized_clock():
    panel = {"x": result(100000., .3), "y": result(120000., .501),
             "z": result(110000., .50099, base=101000.)}
    assert study.summarize(panel) == dict(best="y", passed=["y", "z"], stress_witnesses=["z"],
                                          chronological=["z"])


def test_feasible_baseline_cannot_beat_upper_bound_or_hide_drawdown():
    with pytest.raises(AssertionError):
        study.summarize({"x": result(1001., .4, base=1020.)})
    invalid = result(120000., .55)
    invalid["bounded"]["max_dd"] = .501
    with pytest.raises(AssertionError):
        study.summarize({"y": invalid})
