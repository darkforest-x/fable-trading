import pytest

from yoyo.research_workspace.spike_goal import mac_half_echo as m


def test_only_a_prior_eligible_m30_sweep_in_the_same_symbol_week_can_link():
    q = m.data.mac.half.STEP
    t = dict(model="M1-C",side=1,event="V4.2/s",symbol="ETH",time=q+m.o.FIVE,end_i=80,draw=0,score=54)
    b = dict(t,model="M2-A",event="V3/e",time=2*q+m.o.FIVE,score=55,price=9,stop=8,targets=[11,13],i=12)
    def linked(a):
        return m.mac.old.cohort(dict(tickets=[a]),dict(tickets=[b]))[0]
    assert linked(t)=={"V3/e":"V4.2/s"}
    for change in (dict(time=b["time"]),dict(symbol="BTC"),dict(end_i=90),dict(draw=1)):
        assert not linked(dict(t,**change))


def test_price_crossings_must_not_decide_the_chart_clock():
    q = m.data.mac.half.STEP
    record = dict(clock="30m",decision=2*q,earlier=q+m.o.FIVE,box=dict(ready=q))
    rows = {"k":dict(time=2*q+m.o.FIVE)}
    m.times({"k":record},rows)
    assert record["clock"]=="30m"
    with pytest.raises(AssertionError):
        m.times({"k":dict(record,earlier=q)},rows)
