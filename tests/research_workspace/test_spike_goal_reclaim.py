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


def test_deduplication_drops_the_same_contract_and_its_control_group():
    from yoyo.research_workspace.spike_goal import reclaim_capital as engine
    basic = dict(symbol="A",time=4,end_i=99,side=1,price=10.,stop=9.,targets=[12.,13.])
    base = [dict(basic,event="old",draw=0)]
    extra = [dict(basic,event="new",draw=0), dict(basic,event="new",draw=1),
             dict(basic,event="later",draw=0,time=9),dict(basic,event="different",draw=0,stop=8.)]
    added, duplicate = engine.distinct(base,extra)
    assert duplicate == {"new":"old"}
    assert [t["event"] for t in added] == ["later","different"]


def test_account_delta_includes_admission_displacement():
    from yoyo.research_workspace.spike_goal import reclaim_capital as engine
    before = dict(accepted=[dict(event="a",net=3.)],end=1003.)
    after = dict(accepted=[dict(event="b",net=2.)],end=1002.)
    assert engine.delta(before,after,{"b"}) == dict(added=1,net=2.,win=1,displaced=["a"],indirect=[],delta=-1.)
