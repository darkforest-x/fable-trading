import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_rank_change as m


def sample():
    grid = np.arange(290)*m.o.FIVE
    prices = {s:np.ones(290)*k for k,s in enumerate("ABCDE",start=1)}
    prices["A"][276],prices["A"][288] = .6,.8
    prices["B"][276:289] = .7*2
    return grid,prices


def query(grid,prices,side=1):
    t = dict(i=289,time=int(grid[289]),symbol="A",side=side)
    return m.observe(t,list(prices),prices,grid)


def test_low_rank_can_improve_without_majority_and_before_the_entry_bar(tmp_path):
    grid,prices = sample()
    long,row = query(grid,prices)
    short,other = query(grid,prices,-1)
    assert row["wins"]==1 and row["before"]==0 and row["others"]==4 and row["keep"]
    assert other["before"]==4 and other["wins"]==3 and not other["keep"]
    prices["A"][-1] = .01
    prices["A"][1:276] = 10.
    assert query(grid,prices)==(long,row)
    prices["A"][288] = .6
    flat,v = query(grid,prices)
    assert not v["keep"]
    prices["A"][288] = .5
    prices["A"][276] = .8
    fall,w = query(grid,prices,-1)
    assert w["keep"]
    assert m.invoke(m.build(tmp_path),[long,short,flat,fall])==[
        dict(counts=[0,1],keep=True),dict(counts=[4,3],keep=False),
        dict(counts=[0,0],keep=False),dict(counts=[3,4],keep=True)]


def test_ties_do_not_count_and_missing_values_cannot_change_the_roster():
    grid,prices = sample()
    prices["A"][288] = prices["B"][288]/2
    assert query(grid,prices)[1]["wins"]==0
    prices["B"][276] = np.nan
    with pytest.raises(AssertionError):
        query(grid,prices)
    grid,prices = sample()
    grid[276] -= m.o.FIVE
    with pytest.raises(AssertionError):
        query(grid,prices)
