import pytest

from yoyo.research_workspace.spike_goal import mac_reclaim_first as m


def test_sweep_is_still_m15_and_same_bar_not_allowed(tmp_path):
    step = m.o.FIVE
    w = dict(symbol="ETH",week="w",t=3*step,ready=0,bottom=100)
    r = dict(symbol="ETH",week="w",t=4*step,model="M2-A",side=1,arm="V3",close=100,source=1)
    q = m.query(r,w)
    assert q==m.query(dict(r,entry=50,net_r=-2),w)
    assert m.base.native.invoke(m.build(tmp_path),[q,dict(q,decision=3*step),dict(q,ready=1),
             dict(q,step=3*step),dict(q,close=99),dict(q,decision=6*step,step=3*step)])==[
             True,False,False,False,False,True]
    with pytest.raises(AssertionError):
        m.query(dict(r,week="prior"),w)


def test_earliest_order_wins_even_when_later_close_would_pass():
    def order(i,k,price):
        return dict(event="V3/ETH/w/M2-A/"+str(k),model="M2-A",symbol="ETH",time=i*m.o.FIVE,
                    draw=0,close=price)
    late,early = order(7,900,110),order(6,1200,95)
    picks = m.chain.first.select([late],[early])
    assert list(picks.values())==[(early["time"],1,early["event"])]
