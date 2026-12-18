from yoyo.research_workspace.spike_goal import single_m2_echo as m


def test_weekly_m2_uses_the_same_precursor_and_excludes_earlier_weekly_m1():
    base = dict(side=1,draw=0,score=60,price=10.,i=1,end_i=9,stop=8.,symbol="S",targets=[14.,20.])
    watch = dict(base,model="M1-C",event="V4.2/s",time=2*m.o.FIVE)
    a = dict(base,model="M1-A",event="V3/a",time=3*m.o.FIVE)
    b = dict(base,model="M2-A",event="V3/b",time=4*m.o.FIVE)
    chosen,_ = m.echo.links([watch],[a,b],arm="V4.2",models=("M2-A",))
    assert chosen=={"V3/b":"V4.2/s"}


def test_exit_close_and_expiry_cross_are_distinct_from_two_r():
    t = dict(i=1,last=3,end_i=4,price=10.,time=1,symbol="S",targets=[12.,20.],
             legs=[dict(key="a/0",reason=4,exit_price=12.),dict(key="a/1",reason=5)],net_r=1.0)
    evidence = m.outcome(t,dict(quote=10.,upper=11.,box=dict(mid=15.)),{"S":([17.,10.,11.,12.,16.],[])},range(5))
    summary = m.summarize([evidence])
    assert summary["paid_2r"]==1 and summary["paid_high"]==0
    assert summary["upper"]==dict(waiting=1,by_last=1,by_expiry=1)
    assert summary["midpoint"]==dict(waiting=1,by_last=0,by_expiry=1)
