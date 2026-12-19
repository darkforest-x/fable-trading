import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_swing_pool as m


def test_original_cap_and_next_quote_do_not_affect_swing():
    grid = np.arange(290)*m.o.FIVE
    prices = np.full(290,100.)
    prices[289] = 999.
    t = dict(symbol="A",model="M1-A",side=1,time=grid[289],i=289)
    row = dict(t,origin=grid[281],signal=grid[288],target=110.,close=100.,keep=False)
    q = m.probe(row,t,{"A":(prices,)},grid)
    assert not m.old.witness(q)["keep"]
    assert q==m.probe(dict(row,keep=True),t,{"A":(prices,)},grid)
    prices[1] = 110.
    assert m.old.witness(m.probe(row,t,{"A":(prices,)},grid))["keep"]


def test_only_the_second_leg_can_count_for_the_final_target():
    def ticket(name,a,b):
        return dict(event=name,legs=[dict(key="z/1",reason=b),dict(key="z/0",reason=a)])
    rows = [ticket("a",4,2),ticket("b",4,4),ticket("c",2,2)]
    assert m.totals(rows,{"a","c"})==dict(n=2,first=1,final=0)
    assert m.totals(rows,{"b"})==dict(n=1,first=1,final=1)
    with pytest.raises(AssertionError):
        m.totals([ticket("a",2,4)],{"a"})
