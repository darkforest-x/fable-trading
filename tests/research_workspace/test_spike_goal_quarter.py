import pytest

from yoyo.research_workspace.spike_goal import quarter as q


def test_pending_only_and_failed_first_quote_consumes_identity():
    later = dict(t=7200000, event="a", model="M1-C", levels=[1, 2, 3])
    early = dict(t=4500000, event="a", model="M1-C", plan_time=3600000, msb=3600000,
                 close=9., reference=9., skip="next_quote/insufficient_room")
    assert q.merge([later], [early]) == [early]
    change = q.compare({"a":later}, {"a":early})["a"]
    assert change == dict(before=True, after=False, change="earlier", prior_t=7200000)
    for issue in [dict(t=7200000), dict(plan_time=2700000), dict(model="M4-A"),
                  dict(msb=7200000), dict(reference=10.)]:
        with pytest.raises(AssertionError):
            q.merge([], [dict(early, **issue)])


def test_new_feed_cannot_change_an_hourly_m2_or_remove_prior_decision():
    prior = {"z":dict(t=7200000, event="z", model="M2-A")}
    assert q.compare(prior, prior)["z"]["change"] == "same"
    with pytest.raises(AssertionError):
        q.compare(prior, {})
    with pytest.raises(AssertionError):
        q.compare(prior, {"z":dict(prior["z"], t=6300000)})
    with pytest.raises(ValueError):
        q.radar.retest_clock("not the pinned source")


def test_quarter_execution_cannot_mix_in_prior_experiments():
    from yoyo.research_workspace.spike_goal import quarter_capital as cash
    old = dict(periods={"primary": {"tickets": [1,2]}})
    assert cash.reference("primary", [old]) == old["periods"]["primary"]
    with pytest.raises(AssertionError):
        cash.reference("primary", [old, old])
