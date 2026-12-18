import pytest

from yoyo.research_workspace.spike_goal import reclaim as x


def test_native_recovery_requires_real_closed_plan():
    step = x.o.QUARTER
    row = dict(model="M1-C", recovery=True, side=1, ready=0, broken=4*step, msb=6*step, t=7*step,
               high=110.,low=100.,mid=105.,target=110.,extreme=91.,line=93.82,reference=101.,
               plan_time=6*step,close=101.)
    x.check(row)
    for change in (dict(extreme=93.82),dict(recovery=False),dict(msb=9*step),dict(reference=99.),
                   dict(plan_time=7*step),dict(mid=106.)):
        with pytest.raises(AssertionError):
            x.check(dict(row,**change))


def test_shared_weeks_are_evaluated_only_once():
    batch = dict(week="week",period="primary",start=1,cutoff=2,prefix_check=None,missing=[],feed_sha="x")
    second = dict(batch,period="recent")
    tasks, order = x.schedule([dict(batches=[b]) for b in (batch,second)])
    assert len(tasks) == 1 and order == [("primary","x"),("recent","x")]
    with pytest.raises(AssertionError):
        x.schedule([dict(batches=[batch,dict(second,missing=["X"])])])
