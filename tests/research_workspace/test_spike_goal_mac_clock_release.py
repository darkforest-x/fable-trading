import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_clock_release as m


def test_eth_receipt_is_the_daily_relay_not_its_pool_alias():
    key = "D1Watch/Weekly/V3/ETH-USDT-SWAP/2026-12-14/M2-A/1797467400"
    ref = dict(proof={key:dict(signal=1797469500000)})
    original = dict(event=key)
    alias = dict(event=key.removeprefix("D1Watch/"))
    assert m.eth_case(ref,dict(accepted=[alias,original]))==original
    assert m.eth_case(ref,dict(accepted=[alias])) is None


def test_earlier_payer_may_displace_a_different_symbol_after_refill(tmp_path):
    grid = np.arange(11)*m.o.FIVE
    market = {s:(np.full(11,100.),np.zeros(11)) for s in "ABCD"}
    def make(k,i,z,r):
        leg = dict(j=z,gross=r,fees=0.,funding=0.,friction=0.,net=r)
        return dict(event=k,symbol=k,time=int(grid[i]),i=i,last=z,end_i=10,draw=0,legs=[leg,leg],
                    side=1,score=1,model="M2-A",net_r=r,price=100.,risk=2.)
    rows = [make("A",1,4,30.),make("B",1,7,1.),make("C",3,8,-1.),make("D",4,6,2.)]
    exe = m.policy.shadow.seat.build(tmp_path)
    eligible = {"B","C","D"}
    old = m.prior.reserve(rows,eligible,{},market,grid,exe)
    new = m.refilled(rows,eligible,{},market,grid,exe)
    assert old["virtual"]==["A"] and not new["virtual"]
    delta = m.migration(old,new)
    assert [v["event"] for v in delta["admitted"]]==["C"]
    assert [v["event"] for v in delta["displaced"]]==["D"]
    assert delta["delta"]==pytest.approx(delta["net_added"]-delta["net_displaced"]+delta["resized"])
    assert delta["net_added"]<0<delta["net_displaced"]
    same = m.refilled(rows,set(market),{},market,grid,exe)
    assert same["accepted"]==m.prior.reserve(rows,set(market),{},market,grid,exe)["accepted"]
