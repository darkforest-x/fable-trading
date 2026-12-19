import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_clock_attribution as m


def test_virtual_companion_and_released_capital_are_distinct():
    rows = [dict(event=k,symbol=k,i=i,last=z,score=5) for k,i,z in
            [("a",1,3),("b",1,4),("c",2,7),("d",3,5),("e",5,8)]]
    paid = dict(accepted=[dict(event=k,net=v) for k,v in zip("bde",[2.,-3.,5.])],
                virtual=["a"],components=dict(net=4.))
    values,types = m.occupancy(rows,paid)
    assert types==dict(b="with_virtual",d="with_funded",e="empty")
    assert values["with_funded"]["net"]==-3.


def test_calendar_bridge_does_not_count_a_carried_balance_as_better_performance():
    def account(initial,change,edge):
        return dict(events=[],funded=[],common=dict(before=initial,growth=change),
                    edge=dict(change=edge),baseline=dict(end=1000+edge+initial*change))
    a,b = account(950.,.2,-50.),account(1000.,.2,60.)
    parts = m.compare(a,b)
    assert parts["delta"]==pytest.approx(120.)
    assert parts["carry"]==pytest.approx(10.)
    assert parts["different_path"]==0.


def test_seven_partial_and_full_months_sum_to_end_without_reset():
    a,z = m.chain.WINDOWS["recent"]
    grid = np.arange(a,z+m.o.FIVE,m.o.FIVE)
    curve = np.linspace(1000.,1210.,len(grid))
    parts = m.cuts("recent",grid,curve)
    assert len(parts["months"])==7
    assert parts["common"]["after"]==parts["edge"]["before"]
    assert parts["dec17_beijing"]["change"]==pytest.approx(210./183)
