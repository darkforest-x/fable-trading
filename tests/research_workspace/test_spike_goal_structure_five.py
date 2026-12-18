import pytest
from yoyo.research_workspace.spike_goal import structure_five as s
from yoyo.research_workspace import playbook_forward as fw


def test_only_closed_structural_charts():
    body = s.source()
    assert "PlaybookModelV3Engine.compute" not in body and "PlaybookModelV4Engine.compute" in body
    assert "period: .m5" in body and "rangePeriod: .h1" in body and "low, high: Double" not in body


def test_known_interval_tail_without_another_mother_close():
    end = s.x.WINDOWS["primary"][1]
    batch = dict(period="primary",start=end-s.p.DAY,expires=end+s.p.DAY,cutoff=end-s.o.QUARTER)
    assert s.boundary(batch,False)==(batch["cutoff"],end-s.o.FIVE)
    mon = dict(batch,start=end-2*s.p.DAY,cutoff=end-s.p.DAY,monday=True)
    assert s.boundary(mon,False)==(mon["cutoff"],mon["cutoff"])


def test_reaggregate_and_reject_drift():
    rows = [(i*s.o.FIVE,1.,2.,.5,1.,1.) for i in range(5)]
    q = dict(time=0,open=1.,high=2.,low=.5,close=1.,volume=3.)
    assert len(s.constituents(fw,rows,[q]))==5
    with pytest.raises(AssertionError):
        s.constituents(fw,rows,[dict(q,high=2.1)])


def test_no_warning_or_invalid_plan_becomes_a_trade():
    from yoyo.research_workspace.spike_goal import structure_five_capital as a
    rows = [dict(model="M2-D",levels=[1,2,3]),dict(model="M1-A",skip="no_plan"),
            dict(model="M1-C",levels=[1,2,3])]
    assert a.available(rows)==[rows[2]]
    assert a.ARMS==s.ARMS
