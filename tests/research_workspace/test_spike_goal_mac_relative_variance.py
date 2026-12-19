import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_relative_variance as m


def test_only_recent_variance_concentration_counts_not_direction_or_quote(tmp_path):
    grid = np.arange(290)*m.o.FIVE
    prices = {k:np.ones(290) for k in "ABC"}
    prices["A"][288:] = .98
    prices["B"][1:] = .5
    prices["C"][1:] = 1.1
    def ask(k,side):
        return m.observe(dict(i=289,time=int(grid[-1]),symbol=k,side=side),list(prices),prices,grid)
    q,v = ask("A",-1)
    assert v["keep"] and v["wins"]==2 and v["share"]==1.
    prices["B"][-1] = 0.
    assert ask("A",1)==(q,v)
    prices["C"] = prices["A"].copy()
    tied = ask("A",1)
    assert not tied[1]["keep"] and tied[1]["wins"]==1
    assert m.pool.native.invoke(m.pool.build(tmp_path),[q,tied[0],ask("B",1)[0]])==[True,False,False]


def test_missing_or_flat_day_is_not_a_negative_vote():
    grid = np.arange(290)*m.o.FIVE
    t = dict(i=289,time=grid[-1],symbol="A")
    series = {"A":np.linspace(1.,3.,290),"B":np.ones(290)}
    with pytest.raises(AssertionError):
        m.observe(t,list(series),series,grid)
    series["B"][150] = np.nan
    with pytest.raises(AssertionError):
        m.observe(t,list(series),series,grid)
