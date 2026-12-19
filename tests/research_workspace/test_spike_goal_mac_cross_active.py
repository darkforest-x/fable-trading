from yoyo.research_workspace.spike_goal import mac_cross_active as m


def test_escape_requires_two_consecutive_closes_on_same_side():
    h = m.H
    w = dict(t=4*h+m.o.QUARTER,ready=0,upper=20,bottom=10)
    assert m.escape(w,{0:15,h:9,2*h:21,3*h:20,4*h:21}.__getitem__) is None
    assert m.escape(w,{0:15,h:10,2*h:11,3*h:9,4*h:8}.__getitem__)==dict(at=4*h,first=9,second=8)
    assert m.escape(w,{0:15,h:21,2*h:22}.__getitem__)==dict(at=2*h,first=21,second=22)


def test_eth_escape_was_known_before_wick_without_later_closes():
    h = m.H
    w = dict(t=2*h+2*m.o.QUARTER,ready=0,upper=1422.55,bottom=1350.01)
    values = {0:1369.42,h:1337.80,2*h:1314.45}
    assert m.escape(w,values.__getitem__)["at"]==2*h
    assert m.escape(dict(w,t=2*h),{0:1369.42,h:1337.80}.__getitem__) is None
