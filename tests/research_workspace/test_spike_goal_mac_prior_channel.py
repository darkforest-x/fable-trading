import pytest

from yoyo.research_workspace.spike_goal import mac_prior_channel as m


def test_prior_only_exact_keys_and_full_replacement(tmp_path):
    exe = m.build(tmp_path)
    a,b,c,d = "ETH/M2-A/1","ETH/M2-A/-1","ETH/M2-B/1","BTC/M2-A/1"
    queries = {str(t)+k:dict(signal=t,channel=k) for t in (10,11,20,21) for k in (a,b,c,d)}
    history = {10:{a:1.,b:-2.,c:0.},20:{b:1.},30:{c:4.}}
    votes = m.decisions(queries,history,exe)
    assert {k for k,v in votes.items() if v["allowed"]}=={"11"+a,"20"+a,"21"+b}
    assert votes["10"+a]["cutoff"] is None
    assert votes["21"+a]["previous"] is None
    assert votes["11"+c]["previous"]==0
    first = {k:q for k,q in queries.items() if q["signal"]<=20}
    assert m.decisions(first,{10:history[10]},exe)=={k:votes[k] for k in first}


def test_snapshot_counts_all_raw_plans_once_at_independent_risk():
    step = m.o.FIVE
    grid = [0,step,2*step,3*step]
    row = dict(event="a",symbol="ETH",model="M2-A",side=1,draw=0,i=1,last=3,
               time=step,legs=[dict(j=2),dict(j=3)],risk=2,price=100,net_r=1.)
    other = dict(row,event="b",risk=1,net_r=-1.)
    summary = m.snapshot([row,other],grid,0,3*step)
    assert summary["ETH/M2-A/1"]==pytest.approx(.01-.0075)
    for items in ([row,row],[dict(row,draw=1)],[dict(row,last=2)]):
        with pytest.raises(AssertionError):
            m.snapshot(items,grid,0,3*step)
    with pytest.raises(AssertionError):
        m.snapshot([row],grid,0,2*step)
