"""A realized funding query cannot use the same or a future settlement."""
import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_prior_funding as m


def rate(time,value):
    return dict(time=time,kind=1,symbol="ETH",rate=value)


def ask(time,event,side=1,symbol="ETH"):
    return dict(time=time,kind=0,symbol=symbol,side=side,event=event)


def test_exact_time_zero_rates_other_symbols_and_truncation(tmp_path):
    exe = m.build(tmp_path)
    rows = [ask(1,"a"),rate(1,-.0002),ask(2,"b"),ask(2,"c",symbol="BTC"),rate(2,0.),
            ask(3,"d"),rate(3,.001),ask(4,"e",-1),ask(5,"f")]
    proof = m.replay(rows,exe)
    assert [v["keep"] for v in proof.values()]==[False,True,False,False,True,False]
    assert proof["b"]["settlement"]==1 and proof["d"]["rate"]==0.
    assert proof["c"]["rate"] is None
    assert m.replay(rows[:5],exe)=={k:proof[k] for k in "abc"}


def test_archived_funding_must_match_charged_vector():
    grid = np.array([1,2])*m.o.FIVE
    items = [dict(draw=0,symbol="X",time=int(grid[1]),i=1,side=1,event="x")]
    fees = {"X":dict(ticks=[(int(grid[0]),.002),(int(grid[1]),.001)])}
    with pytest.raises(AssertionError):
        m.timeline(items,{"X":(None,[.003,.001])},grid,fees,0)
