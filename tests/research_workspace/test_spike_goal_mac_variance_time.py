import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_variance_time as m


def data(side=1):
    at = 1797469500000
    grid = np.arange(-288,2)*m.o.FIVE+at
    values = np.array([100.,101.]*145)
    row = dict(symbol="ETH",signal=at,side=side,model="M1-C" if side==1 else "M1-D",
               close=100.,mid=100.+side,stop=100.-side,target=100.+2*side)
    offer = dict(side=side,model=row["model"],symbol="ETH",time=at+m.o.FIVE,i=289)
    return row,offer,{"ETH":(values,)},grid


def test_variance_only_uses_closed_prices_and_preserves_both_directions(tmp_path):
    queries = []
    for side in (-1,1):
        r,t,market,grid = data(side)
        query = m.ask(r,t,market,grid)
        market["ETH"][0][-1] = np.nan
        assert m.ask(r,dict(t,last=999,net_r=-10.),market,grid)==query
        v = m.forecast(query)
        assert v["estimate"]==3*m.o.FIVE and v["keep"] and not v["baseline"]
        flat = dict(query,closes=[100.]*289)
        w = m.forecast(flat)
        assert w["estimate"]==w["maximum"] and w["keep"]==w["baseline"]
        queries.extend([query,flat])
    m.check(m.build(tmp_path),queries,[m.forecast(q) for q in queries])


def test_missing_or_misaligned_bar_does_not_become_low_variance():
    r,t,market,grid = data()
    grid[50] += 1
    with pytest.raises(AssertionError):
        m.ask(r,t,market,grid)
    grid[50] -= 1
    market["ETH"][0][4] = np.nan
    with pytest.raises(AssertionError):
        m.ask(r,t,market,grid)


def test_forecast_error_only_uses_funded_original_membership():
    items = [dict(event="a",draw=0,i=2,last=14),dict(event="b",draw=0,i=3,last=5)]
    proof = {"a":dict(estimate=6*m.o.FIVE,maximum=36*m.o.FIVE)}
    assert m.durations(items,proof,{"a"})==dict(n=1,actual=1.,estimated=.5,late=1,mae=.5,baseline_mae=2.)
