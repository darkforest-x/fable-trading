import pytest

from yoyo.research_workspace.spike_goal import hour_cloud as h


def test_origin_is_not_the_time_of_first_observation():
    step = h.cloud.k.H
    item = dict(t=4*step,confirmed=3*step,event="V3/ETH-USDT-SWAP/w/M3-B/3600",symbol="ETH-USDT-SWAP",
                box=dict(low=5),side=-1,model="M3-B",volume=dict(impulse=.7))
    result = h.link(item,0)
    assert result["key"]=="ETH-M3-B-60" and result["confirmed"]==3*step
    assert result["t"]==4*step and result["level"]==5


def test_must_match_each_stage_not_just_the_last_label():
    stage = dict(kind="M3-B",stage="watch",t=2,close=2.3)
    row = dict(symbol="ETH",model="M3-B",key="a",t=2,confirmed=2,level=3.,impulse=2.,stages=[stage])
    current = dict(row,stages=[dict(stage,model="M3-B")])
    assert h.audit([current],[row])["common"]==1
    assert h.audit([dict(current,t=3)],[row])["common"]==0
    current["stages"][0]["close"]=2.31
    with pytest.raises(AssertionError):
        h.audit([current],[row])


def test_no_cherry_picking_a_single_order_or_backdating_the_quote():
    from yoyo.research_workspace.spike_goal import hour_cloud_capital as ledger
    r = dict(arm="V3",model="M3-B",follow=True,expanding=True,entry=4.,t=0,entry_time=h.o.FIVE,
             levels=[5.,3.,2.],volume=dict(impulse=2.,retest=.8))
    data = dict(batches=[dict(period="preceding",rows=[r])])
    assert ledger.validate(data)==("preceding",r)
    data["batches"][0]["rows"].append(r)
    with pytest.raises(AssertionError):
        ledger.validate(data)
    data["batches"][0]["rows"]=[dict(r,entry_time=0)]
    with pytest.raises(AssertionError):
        ledger.validate(data)
