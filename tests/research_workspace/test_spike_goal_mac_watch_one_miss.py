import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_watch_one_miss as m


def test_an_omitted_win_changes_later_size_without_freeing_shadow_for_a_replacement():
    def ticket(i,k):
        leg = dict(j=i+1,net=1.,gross=1.,funding=0.,friction=0.,fees=0.)
        return dict(event=k,score=80,i=i,last=i+1,symbol="A",price=10.,risk=1.,net_r=1.,
                    model="M2-A",side=1,legs=[leg,leg])
    rows = [ticket(0,"a"),ticket(1,"b")]
    market = {"A":(np.full(3,10.),np.zeros(3))}
    grid = np.arange(3)
    full = m.c.allocate(rows,market,grid)
    after = m.omit(rows,"a",market,grid)
    assert after["end"]==pytest.approx(1010.)
    assert full["end"]-full["accepted"][0]["net"]==pytest.approx(1010.1)
    assert after["trades"]==1
    with pytest.raises(AssertionError):
        m.omit(rows,"x",market,grid)
