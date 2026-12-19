from yoyo.research_workspace.spike_goal import mac_middle_clocks as clocks


def test_only_original_long_weekly_confirmations():
    t = dict(event="H1/V3/A/w/M2-A/0",draw=0,model="M2-A",side=1)
    assert clocks.weekly(t)
    for args in (dict(draw=1),dict(side=-1),dict(event="H1/V4.2/A/r/M2-A/0"),dict(model="M1-C")):
        assert not clocks.weekly(dict(t,**args))


def test_choose_latest_strictly_earlier_cross_even_if_lower_one_would_pass(tmp_path):
    q = clocks.o.QUARTER
    at = clocks.o.millis("2026-12-17")
    t = dict(event="H2/V3/A/2026-12-14/M2-A/0",time=at+clocks.o.FIVE,i=1,end_i=6,
             draw=0,side=1,symbol="A",model="M2-A")
    def w(k,delta,upper):
        return dict(week="2026-12-14",event=k,symbol="A",t=at-delta,ready=at-5*q,previous=10.,
                    line=9.,low=8.,bottom=10.,upper=upper,end_i=6)
    watch = dict(old=w("old",2*q,14.),new=w("new",q,18.),same=w("same",0,12.))
    row = clocks.check([t],watch,{"A":([13.,20.],)},[at],clocks.mid.build(tmp_path))[t["event"]]
    assert row["parent"]=="new" and row["mid"]==14. and not row["keep"]
