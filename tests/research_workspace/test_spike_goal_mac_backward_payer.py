import numpy as np

from yoyo.research_workspace.spike_goal import mac_backward_payer as m


def test_midpoint_requires_earlier_cross_and_closed_reclaim_under_native_rules(tmp_path):
    exe = m.compile_rules(tmp_path)
    step = m.o.QUARTER
    q = dict(bottom=100.,upper=120.,crossing=2*step,ready=step,decision=3*step,close=110.)
    probes = [q,dict(q,decision=2*step),dict(q,close=109.9),dict(q,ready=2*step)]
    assert m.peers.old.invoke(exe.mid,probes)==[True,False,False,False]
    assert m.peers.old.invoke(exe.cross,probes)==[True,False,True,False]
    ticks = [dict(time=100,kind=1,symbol="A",rate=.01),
             dict(time=200,kind=0,symbol="A",event="old",side=1),
             dict(time=200,kind=1,symbol="A",rate=-.01),
             dict(time=201,kind=0,symbol="A",event="new",side=1)]
    flags = m.funds.replay(ticks,exe.funding)
    projected = [m.payer.project(v) for v in flags.values()]
    assert m.peers.old.invoke(exe.payer,projected)==[True,False]
    assert [v["settlement"] for v in projected]==[100,200]


def test_daily_observation_must_predate_decision_and_cannot_use_next_quote():
    day = 2*m.p.DAY
    grid = np.array([day,day+m.o.FIVE,day+2*m.o.FIVE])
    item = dict(side=1,draw=0,event="Weekly/V3/X",symbol="X",model="M2-A",time=grid[1],i=1)
    status = {"V4.2":dict(key="k",origin=0,ready=0)}
    states = {("X",day):status}
    qualify = m.weeks.watch.qualify
    assert not qualify([item],states,grid)
    assert qualify([dict(item,time=grid[2],i=2)],states,grid)
    states["X",day-m.p.DAY] = status
    assert qualify([item],states,grid)
