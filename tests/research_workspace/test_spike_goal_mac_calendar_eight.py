import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_calendar_eight as m


def test_monthly_source_uses_h8_signal_delayed_price_and_original_week():
    signal = 1783008000000
    end = m.eight.m.pace.week_window(signal)["expires"]
    grid = [signal,signal+m.o.FIVE,end,end+m.o.FIVE]
    window = signal,end+m.o.FIVE
    row = dict(i=1,end_i=2,event="V3/ETH/2026-06/M2-A/123",side=1,model="M2-A",time=grid[1],draw=0)
    assert m.source_ids([row,dict(row,draw=1,time=0)],grid,window)=={row["event"]}
    for changes in (dict(i=0),dict(time=grid[1]+m.o.FIVE),dict(end_i=3),dict(side=-1),
                    dict(model="M2-D"),dict(event="V4.2/other")):
        with pytest.raises(AssertionError):
            m.source_ids([dict(row,**changes)],grid,window)
    with pytest.raises(AssertionError):
        m.source_ids([row,row],grid,window)


def test_simultaneous_settlement_and_delayed_quote_never_override_prior_rate(tmp_path):
    grid = np.arange(10,17,dtype=np.int64)*m.o.FIVE
    stamps = list(map(int,grid))
    fees = {"ETH":{"ticks":[(stamps[0],.001),(stamps[3],-.001),(stamps[-1],0.)]}}
    market = {"ETH":(None,[.001,0.,0.,-.001,0.,0.,0.])}
    tools = m.funds.build(tmp_path),m.payer.build(tmp_path)
    def offer(index):
        return dict(event=str(index),time=stamps[index],symbol="ETH",i=index,side=1,draw=0)
    result = m.prior([offer(1),offer(4),offer(5)],market,grid,fees,stamps[0],*tools)
    assert not result["1"]["keep"] and result["1"]["rate"] is None
    assert result["4"]["keep"] and result["4"]["settlement"]==stamps[0]
    assert not result["5"]["keep"] and result["5"]["settlement"]==stamps[3]
