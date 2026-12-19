from yoyo.research_workspace.spike_goal import mac_peer_first_exit as m


def test_latest_peer_batch_excludes_self_and_counts_each_coin_once(tmp_path):
    def message(k,s,t,**kw):
        return dict(dict(model="M1-A",side=1,week=1,event=k,symbol=s,time=t),**kw)

    def receipt(k,s,t,paid,quote=2,**kw):
        return message(k,s,t,paid=paid,quote=quote,score=70,**kw)

    src = [message("x","X",1),receipt("a","A",4,True),receipt("a2","A",4,False,3),
           receipt("b","B",4,True),message("y","X",4),message("z","A",4),
           receipt("q","X",5,True),receipt("r","A",5,True,side=-1),
           receipt("s","B",5,True,model="M4-A"),message("u","X",5),message("v","Y",5),
           message("w","Z",6,week=6)]
    proof = m.listen(src)
    expected = [False,False,True,False,True,False]
    assert proof["y"]["votes"]=={"a2":False,"b":True}
    assert proof["u"]["clock"]==4
    assert [v["keep"] for v in proof.values()]==expected
    assert m.invoke(m.build(tmp_path),src)==expected


def test_receipt_never_reads_final_leg_or_draw():
    t = dict(event="a",symbol="A",model="M2-A",side=1,draw=0,time=m.o.FIVE,i=1,score=70,
             targets=[5,10],legs=[dict(key="a/0",j=2,exit_time=400000,reason=4,exit_price=5),dict(key="a/1")])
    grid = [0,m.o.FIVE,2*m.o.FIVE]
    events = m.messages([t,dict(draw=1)],grid)
    assert events[0]["time"]==0 and "paid" not in events[0]
    assert events[1]["time"]==600000 and events[1]["paid"]
    t["legs"][1]["reason"] = 3
    assert m.messages([t],grid)==events
