from yoyo.research_workspace.spike_goal import mac_reclaim_middle as m


def test_exact_reclaim_means_original_mid_and_no_reordered_clocks(tmp_path):
    t = dict(ready=1,crossing=2,decision=3,bottom=10,upper=14,close=12)
    assert m.native.invoke(m.build(tmp_path),[t,dict(t,close=11.9),dict(t,decision=2),
                         dict(t,crossing=1),dict(t,upper=9)])==[True,False,False,False,False]


def test_query_ignores_next_price_and_weekly_box_midpoint():
    q = m.o.QUARTER
    t = dict(model="M2-A",side=1,symbol="A",time=q*3+m.o.FIVE,i=1)
    w = dict(symbol="A",ready=q,t=2*q,bottom=10.,upper=14.)
    probe = dict(ready=q,crossing=2*q,decision=3*q,bottom=10.,close=12.)
    info = dict(earlier=2*q,decision=3*q,upper=14.,box=dict(mid=85.),clock="15m")
    for price in [1.,1000.]:
        assert m.query(t,probe,w,info,{"A":([12.,price],)},[3*q])==dict(probe,upper=14.)
