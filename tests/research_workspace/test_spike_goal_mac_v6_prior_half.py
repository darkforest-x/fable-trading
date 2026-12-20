import pytest

from yoyo.research_workspace.spike_goal import mac_v6_prior_half as study


def test_empty_rank_history_still_requires_a_strictly_earlier_settlement():
    row = dict(symbol="s", signal=30, settlement=20, rate=-.01, side=-1, keep=True)
    approval = dict(symbol="s", signal=30, allowed=True)
    result = study.clock_checks({"a": row}, {"a": approval}, 10, 40)
    assert result["first_used_settlement"] == 20
    for patch in (dict(settlement=30), dict(settlement=0), dict(rate=None), dict(signal=40), dict(keep=False)):
        with pytest.raises(AssertionError):
            study.clock_checks({"a": dict(row, **patch)}, {"a": approval}, 10, 40)
    with pytest.raises(AssertionError):
        study.clock_checks({"a": row}, {"a": dict(approval, excluded="another")}, 10, 40)


def test_original_payer_is_not_forced_to_equal_the_capped_reference():
    fill = dict(event="a", units=2., risk=3., equity=100., net=5.)
    base = dict(accepted=[fill], end=105., max_dd=.01)
    new = dict(orders=[fill], end=105., max_dd=.01)
    assert study.compare(base, new)["same_sizes"]
    new.update(orders=[dict(fill, units=1., net=2.5)], end=102.5)
    assert study.compare(base, new) == dict(same_events=True, same_sizes=False, difference=-2.5)
    with pytest.raises(AssertionError):
        study.compare(base, dict(new, orders=[fill]))


def test_selection_does_not_read_prior_stress_and_keeps_all_hindsight_rows(monkeypatch):
    monkeypatch.setattr(study.m, "pick", lambda groups: "4/8@2x7" if set(groups) == set(study.m.EARLIER) else "")
    keys = [f"2/8@2x{k}" for k in range(10, 16)]
    scan = dict(locked="4/8@2x7", periods={**{n: {} for n in study.m.EARLIER}, "prior": None,
                 "recent": {"all": {k: dict(end=100001., max_dd=.49) for k in keys}}},
                receipts={"recent": {k: [] for k in keys+["4/8@2x7"]}})
    assert study.settings(scan) == ["8/8@2x1", "4/8@2x7", *keys]
    scan["periods"]["recent"]["all"][keys[0]]["end"] = 100000.
    with pytest.raises(AssertionError):
        study.settings(scan)
