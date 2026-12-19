import pytest

from yoyo.research_workspace.spike_goal import mac_recovery_sides as s


def ticket(reasons,values):
    legs = [dict(key="test/"+str(i),reason=r,net=v) for i,(r,v) in enumerate(zip(reasons,values))]
    return dict(legs=legs[::-1],net_r=sum(values)/2)


def test_hit_one_leg_and_lose_more_than_two_wins():
    rows = [ticket([4,4],[.1,.2]),ticket([4,1],[.1,0.]),ticket([1,1],[-1.,-1.])]
    d = s.receipts(rows)
    assert (d["n"],d["midpoint"],d["opposite"],d["wins"])==(3,2,1,2)
    assert d["net"]==pytest.approx(-.8)


def test_far_exit_without_midpoint_or_repriced_legs_is_rejected():
    with pytest.raises(AssertionError):
        s.receipts([ticket([1,4],[0.,1.])])
    with pytest.raises(AssertionError):
        s.receipts([dict(ticket([4,4],[.5,1.]),net_r=1.)])


def test_late_btc_counter_is_exactly_one_symbol_and_only_when_separate():
    b = dict(monday=True,start=0,cutoff=4*s.o.QUARTER,missing=["other"],decisions=8)
    assert s.checked_clocks(b,4,True)==s.checked_clocks(dict(b,decisions=12),4,False)==12
    with pytest.raises(AssertionError):
        s.checked_clocks(b,4,False)
