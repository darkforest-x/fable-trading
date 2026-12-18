import pytest

from yoyo.research_workspace.spike_goal import mac_add_half_capital as m


def ticket(at,source=""):
    return dict(i=at,event=source+"V3/a",symbol="ETH",time=at,end_i=18,side=1,price=10,stop=9,
                targets=[11,12],score=73,draw=0,model="M2-A",last=16,net_r=2,legs=[dict(j=16,net=2)],risk=1)


def test_shared_origin_keeps_both_quotes_and_identical_contract_keeps_earlier_source():
    a = ticket(5,"H2/")
    base = dict(tickets=[a,dict(a,draw=1,time=4)],alternative=[])
    for at in (5,6):
        b = ticket(at)
        other = dict(tickets=[b,dict(b,draw=1,time=2)],alternative=[b])
        book,meta = m.add.merge(base,other,m.pool.eligible,prefix=m.PREFIX)
        assert meta["added"]==([] if at==5 else ["M30/V3/a"])
        assert [r["time"] for r in book["tickets"] if r["draw"]]==([4] if at==5 else [4,2])
        assert [r["event"] for r in book["alternative"]]==meta["added"]


def test_ambiguous_source_identity_fails_closed():
    old = dict(tickets=[ticket(5,"M30/")],alternative=[])
    with pytest.raises(AssertionError):
        m.add.merge(old,dict(tickets=[ticket(6)],alternative=[]),m.pool.eligible,prefix=m.PREFIX)


def test_btc_unit_equivalence_requires_both_native_leg_paths_and_quote_ticks():
    import math
    from copy import deepcopy

    a = dict(ticket(5),symbol="BTC-USDT-SWAP",legs=[dict(key="e/"+str(j),j=16,exit_price=64836.4,exit_time=11,
             funding=.1,net=2.,fees=.01,friction=.01,gross=2.12,reason=4,ambiguous=0) for j in range(2)])
    b = deepcopy(a)
    b["legs"][0]["exit_price"] = math.nextafter(64836.4,math.inf)
    b["net_r"] += 2.e-14
    assert abs(m.btc_roundoff(a,b))<1.e-12
    for field,value in (("exit_price",64836.4000001),("exit_time",12),("reason",1),("fees",.02),("funding",0)):
        changed = deepcopy(b)
        changed["legs"][0][field] = value
        with pytest.raises(AssertionError):
            m.btc_roundoff(a,changed)
