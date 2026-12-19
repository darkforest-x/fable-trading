from yoyo.research_workspace.spike_goal import mac_room_votes as m


def test_latest_signal_strict_prior_week_and_native_rank(tmp_path):
    def row(k,s,at,gain,score=50,week=0):
        return dict(event=k,symbol=s,time=at,week=week,score=score,gain=gain)
    rows = [row("low","a",1,.1),row("high","a",1,.2,60),row("tie","b",2,.2),
            row("bigger","c",2,.3),row("same","c",3,.25),row("split","d",3,.21),
            row("smaller","e",3,.19),row("new","f",10,.5,week=10)]
    got = m.verify(rows,m.build(tmp_path))
    assert not got["tie"]["keep"] and got["tie"]["n"]==1
    assert got["bigger"]["keep"] and got["bigger"]["n"]==1
    assert got["same"]["keep"] and got["same"]["n"]==2
    assert got["split"]["lower"]==2 and got["split"]["n"]==3
    assert not got["smaller"]["keep"]
    assert not got["new"]["n"] and not got["new"]["keep"]


def test_released_positions_are_not_concurrent():
    items = [dict(event=k,symbol=k,i=i,last=z) for k,i,z in (("A",1,3),("B",1,2),("C",3,4))]
    paid = [dict(event=k,net=x) for k,x in zip("ABC",[1.,-2.,3.])]
    got = m.seats(items,dict(accepted=paid,components=dict(net=2.)))
    assert got["first"]==dict(trades=2,wins=2,net=4.)
    assert got["second"]==dict(trades=1,wins=0,net=-2.)
