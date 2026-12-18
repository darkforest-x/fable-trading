import pytest

from yoyo.research_workspace.spike_goal import week_five as w


def test_auxiliary_control_is_full_before_execution_and_rejects_repricing():
    row = dict(arm="V3",t=30,event="a",score=55)
    old = [dict(row,entry_time=35,levels=[1,3,4]),dict(row,t=35,event="late"),dict(row,arm="V4.2")]
    assert w.verify([row],old,30)==1
    with pytest.raises(AssertionError):
        w.verify([dict(row,score=56)],old,30)
    with pytest.raises(AssertionError):
        w.verify([row],old,35)


def test_routes_use_causal_week_and_explicit_own_candle_stream():
    source = w.source()
    assert "evaluate(q,.m15,&auxiliary)" in source and "evaluate(bars,.m5,&direct)" in source
    assert "m15Candles: period == .m15 ? stream : []" in source
    assert "from: wk.readyTime + step" in source
    assert "monday.count == 288" in source
    assert "closed(a.bars, step, at)" in source and "cutoffTime: at" in source


def test_same_origin_does_not_mean_interchangeable_fills():
    from yoyo.research_workspace.spike_goal.week_five_capital import overlap
    row = dict(event="a",model="M1-C",symbol="ETH",side=1,time=100,end_i=40,draw=0,
               price=10,stop=9,targets=[11,12])
    prior = [row,dict(row,event="b"),dict(row,event="c"),dict(row,event="d")]
    new = [row,dict(row,event="b",time=90),dict(row,event="c",time=110),dict(row,event="e"),
           dict(row,event="d",stop=8),dict(row,draw=1)]
    result = overlap(new,prior)
    assert result["timing"]=={"earlier":1,"later":1,"equal":2}
    assert result["identical"]==["a"] and result["direct_only"]==1
