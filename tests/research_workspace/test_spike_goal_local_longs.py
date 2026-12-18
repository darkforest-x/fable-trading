import pytest

from yoyo.research_workspace.spike_goal import local_longs as ll


def test_control_side_cannot_change_or_decide_eligibility():
    ts = [dict(event="a",draw=0,side=1,net_r=-2),dict(event="b",draw=0,side=-1,net_r=5)]
    assert ll.sides(ts+[dict(ts[0],draw=1,net_r=-6)])=={"a"}
    with pytest.raises(AssertionError):
        ll.sides(ts+[dict(ts[0],draw=1,side=-1)])


def test_releasing_capacity_can_displace_a_different_long():
    def account(**rows):
        return dict(end=1000+sum(rows.values()),accepted=[dict(event=k,net=v) for k,v in rows.items()])
    result = ll.allocation(account(a=12,b=-9,c=3),account(a=11,d=1),{"a","c","d"})
    assert result["short_net"]==-9 and result["resized"]==-1
    assert result["new_net"]==1 and result["lost_net"]==3 and result["delta"]==6
    assert result["indirect"]==["d"]
