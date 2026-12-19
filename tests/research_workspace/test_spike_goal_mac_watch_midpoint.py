import numpy as np

from yoyo.research_workspace.spike_goal import mac_watch_midpoint as m


def test_observation_starts_after_quote_and_never_extends_beyond_exit():
    grid = [0,1,2,3,4]
    quote = dict(i=1,last=3,end_i=4,price=10,time=1)
    marks = [20,10,10,11,15]
    assert m.first_close(marks,grid,quote,10)=="already"
    assert m.first_close(marks,grid,quote,11)==3
    assert m.first_close(marks,grid,quote,12) is None


def test_gate_excludes_same_time_sweep_and_ignores_later_quote(tmp_path):
    observer = m.clocks.mid.build(tmp_path)
    when = m.o.millis("2026-12-17")
    week = m.clocks.prior.m.pace.week_window(when)["week"]
    grid = np.array([when,when+m.o.FIVE])
    k = f"D1Watch/Weekly/V3/X/{week}/M2-A/id"
    t = dict(draw=0,symbol="X",event=k,side=1,time=int(grid[1]),i=1,end_i=5)
    w = dict(symbol="X",week=week,ready=when-2*m.o.QUARTER,t=when-m.o.QUARTER,end_i=5,
             bottom=100.,upper=120.,line=87.64,previous=90,low=87.,event="before")
    same = dict(w,t=when,upper=103.,event="now")
    market = {"X":([109,112],)}
    assert not m.checks([t],{"n":same},market,grid,observer)
    proof = m.checks([t],{"n":same,"b":w},market,grid,observer)[k]
    assert proof["parent"]=="before" and not proof["keep"]
    market["X"][0][0] = 110.
    assert m.checks([t],{"b":w},market,grid,observer)[k]["keep"]
