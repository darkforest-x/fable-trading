import pytest

from yoyo.research_workspace.spike_goal import m3_hour_return_capital as m


def test_delayed_parent_never_keeps_the_old_entry_or_controls():
    v = m.o.FIVE
    source = dict(tickets=[dict(event="k",model="M1-C",draw=i,i=1,time=v,end_i=20) for i in range(3)]
                  +[dict(event="other",model="M2-A",draw=0)],alternative=[])
    r = dict(event="k",t=12*v,plan_time=0,entry_time=13*v,expires=20*v)
    block = dict(decisions={"k":dict(skip=True,original=v,reason="reopened",ready=0)},rows=[r])
    kept,later,rejected = m.partition(source,[block])
    assert [t["event"] for t in kept["tickets"]]==["other"]
    assert later=={"k":r} and rejected=={"k"}
    with pytest.raises(AssertionError):
        m.partition(source,[dict(block,rows=[dict(r,entry_time=v)])])
    with pytest.raises(AssertionError):
        m.partition(source,[dict(block,rows=[dict(r,expires=21*v)])])
