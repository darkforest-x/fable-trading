import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_seat_scan as m


def row(name,i=1,z=5,offset=0,payer=True,symbol=None):
    return dict(event=name,symbol=symbol or name,i=i,last=z,offset=offset,
                price=100.,risk=2.,payer=payer,score=5)


def tape(length):
    v = np.zeros((length+1,3))
    v[:-1,1:] = [.5,1.]
    return v


def test_same_risk_at_every_limit_and_half_release_before_new_trade():
    a = tape(4)
    a[1:4,1:] = [.25,.5]
    stack = np.vstack([a,tape(4),tape(3)])
    rows = [row("a"),row("b",offset=5),row("c",2,offset=10)]
    for cap in m.LIMITS:
        curves,fills,why,peak = m.allocate(rows,stack,7,cap)
        assert [r["risk"] for r in fills]==([10.,10.] if cap==2 else [10.,10.,5.])
        assert peak==(2 if cap==2 else 3)
        assert curves[1].max()==20
        assert why["c"]==("capacity" if cap==2 else "funded")
        m.prefix(rows,stack,np.arange(7),cap,curves,fills,why)


def test_virtual_uses_capacity_without_risk_and_unlimited_still_blocks_same_coin():
    rows = [row("x",payer=False),row("y"),row("xx",symbol="x"),row("z")]
    curves,fills,why,peak = m.allocate(rows,tape(4),7,2)
    assert why==dict(x="virtual",y="funded",xx="symbol",z="capacity")
    assert curves[1].max()==10
    curves,fills,why,peak = m.allocate(rows,tape(4),7,0)
    assert peak==3 and why["xx"]=="symbol" and why["z"]=="funded"
    assert curves[1].max()==20


def test_declining_nav_tightens_cap_and_allocation_ignores_future_payouts():
    a = tape(4)
    a[1,0] = -.02
    rows = [row("a"),row("b",2,offset=5),row("c",2,offset=5)]
    stack = np.vstack([a,tape(3)])
    _,fills,why,_ = m.allocate(rows,stack,6,0)
    assert fills[1]["nav"]==980
    assert fills[1]["risk"]==pytest.approx(9.6)
    assert why["c"]=="risk"
    stack[4,0] = .7
    assert m.allocate(rows,stack,6,0)[1]==fills


def test_same_clock_exit_before_reentry_and_limits_on_size():
    rows = [row("first",z=2),row("second",i=2,offset=2,symbol="first")]
    stack = np.vstack([tape(1),tape(3)])
    stack[1,0] = .10
    _,fills,why,peak = m.allocate(rows,stack,6,2)
    assert peak==1 and fills[1]["risk"]==pytest.approx(11.)
    assert m.dollars(1000.,0.,0.,100.,.5)[0]==3.75
    assert m.dollars(1000.,0.,2950.,100.,2.)[0]==1.
    assert m.dollars(1000.,20.,0.,100.,2.)[0]==0.
