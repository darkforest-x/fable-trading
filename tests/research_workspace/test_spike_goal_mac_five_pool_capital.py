import pytest

from yoyo.research_workspace.spike_goal import mac_five_pool_capital as m


def test_delayed_m5_quotes_and_both_structural_arms():
    t = m.o.FIVE
    def sample(arm):
        key = arm+"/ETH"
        common = dict(event=key,symbol="ETH",model="M1-C",side=1,score=82)
        row = dict(common,t=t,entry_time=2*t,entry=100,expires=6*t,levels=[99,101,102],arm=arm)
        fill = dict(common,draw=0,time=2*t,i=2,end_i=6,price=100,stop=99,targets=[101,102])
        return [row],dict(tickets=[fill],alternative=[])
    for arm in m.signal.five.ARMS:
        rows,book = sample(arm)
        m.validate(rows,book)
        with pytest.raises(AssertionError):
            m.validate([dict(rows[0],t=2*t)],book)
        with pytest.raises(AssertionError):
            m.validate(rows,dict(book,alternative=[dict(event="V3/x",model="M2-D")]))
    with pytest.raises(AssertionError):
        m.validate(*sample("V3"))
