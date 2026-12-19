import pytest

from yoyo.research_workspace.spike_goal import mac_dual_middle as m


def test_native_source_diff_is_confined_to_mode():
    before,after = m.single.source(),m.source()
    assert before!=after
    assert before==after.replace("useLastTest:true,confirmationMode: .bothSides",
                                 "useLastTest:true,confirmationMode: .singleSide")
    assert "b.readyTime <= opening" in after and "bar.low < b.lower" in after


def test_strict_wick_and_prior_box():
    step = m.o.QUARTER
    row = dict(ready=step,t=2*step,previous=9,line=10-.618*2,low=8,upper=12,bottom=10)
    m.single.check(row,0,2*step)
    for invalid in [dict(low=row["line"]),dict(ready=2*step),dict(previous=row["line"]-.01)]:
        with pytest.raises(AssertionError):
            m.single.check(dict(row,**invalid),0,2*step)


def test_only_latest_same_week_strict_predecessor_can_link():
    from yoyo.research_workspace.spike_goal import mac_dual_middle_capital as cash
    q = m.o.QUARTER
    t = dict(draw=0,event="eth",model="M2-A",symbol="ETH",time=4*q+m.o.FIVE,side=1,i=13,
             price=14,targets=[16,18],stop=13,end_i=30,score=77)
    def wick(key,i):
        return dict(event=key,time=i*q,score=0,symbol="ETH",end_i=30)
    w = {k:wick(k,i) for i,k in enumerate(("early","later","same"),2)}
    w["other"] = dict(wick("other",3),end_i=29)
    links,_ = cash.cross.earlier.links(w,dict(tickets=[t]))
    assert links=={"eth":"later"}
    row = dict(t=4*q,close=14,symbol="ETH",week="now",model="M2-A",side=1,arm="V3")
    box = dict(w["later"],t=3*q,ready=2*q,week="now",bottom=12)
    assert cash.lower.query(row,box)["crossing"]==3*q
    with pytest.raises(AssertionError):
        cash.lower.query(dict(row,t=3*q),box)
