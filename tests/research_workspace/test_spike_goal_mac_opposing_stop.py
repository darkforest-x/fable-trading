from yoyo.research_workspace.spike_goal import mac_opposing_stop as watch


def test_stop_batches_are_completed_before_signal_and_never_cross_coins_or_weeks(tmp_path):
    def msg(k,time,side=1,week=1,sym="BTC",**kwargs):
        return dict(event=k,week=week,symbol=sym,side=side,time=time,**kwargs)
    rows = [msg("a",1),msg("b",2,-1,stopped=True),msg("c",2),msg("d",2,-1),
            msg("e",3,sym="ETH"),msg("f",4,-1,stopped=True),msg("g",4,-1,stopped=False),
            msg("h",4),msg("j",5,-1,stopped=True),msg("k",6),msg("l",7,week=2)]
    exe = watch.build(tmp_path)
    result = watch.verify(rows,exe)
    assert [k for k,v in result.items() if v["keep"]]==["c","k"]
    assert result["h"]["latest"]=={"f":True,"g":False}
    assert watch.verify(rows[:5],exe)=={k:result[k] for k in ("a","c","d","e")}


def test_ignore_protected_exits_and_control_tickets():
    step = watch.o.FIVE
    leg = dict(key="a/0",j=2,exit_time=step+10,reason=2)
    t = dict(i=1,draw=0,time=step,event="a",symbol="BTC",side=1,legs=[leg,dict(key="a/1")])
    a,b = watch.messages([t,dict(draw=1)],[0,step,step*2])
    assert a["time"]==0 and b["time"]==2*step and not b["stopped"]
    assert "stopped" not in a and "net_r" not in a
