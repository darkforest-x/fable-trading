"""The first and last included M5 returns straddle the correct hour boundary."""
import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_volatility_expansion as m


def sample(i):
    grid = np.arange(291)*m.o.FIVE
    prices = np.ones(len(grid))
    prices[i:] = 2.
    t = dict(i=289,symbol="test",time=grid[289])
    return t,prices,grid


def test_swift_tail_hour_endpoints_and_unseen_quote(tmp_path):
    results = [m.query(*sample(i)) for i in (0,1,276,277,288,289,290)]
    expected = [False,False,False,True,True,False,False]
    assert [v["keep"] for _,v in results]==expected
    assert m.day.pool.native.invoke(m.build(tmp_path),[q for q,_ in results])==expected
    assert results[-1]==results[-2]
    assert results[-1][1]==results[0][1]
    assert results[3][1]["hour"]==pytest.approx(np.log(2)**2/12)


def test_no_gaps_or_padding():
    t,prices,grid = sample(288)
    assert m.query(t,prices,grid)==m.query(t,prices[:289],grid[:289])
    prices[1] = np.nan
    with pytest.raises(AssertionError):
        m.query(t,prices,grid)
    prices[1] = 1.
    grid[0] -= m.o.FIVE
    with pytest.raises(AssertionError):
        m.query(t,prices,grid)
