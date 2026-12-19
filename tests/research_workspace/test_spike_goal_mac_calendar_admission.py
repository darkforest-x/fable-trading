from yoyo.research_workspace.spike_goal import mac_calendar_admission as m


def tick(i,s,rate):
    return dict(time=i*m.o.FIVE,kind=1,symbol=s,rate=rate)


def signal(i,k,s,side=1):
    return dict(time=i*m.o.FIVE,kind=0,event=k,symbol=s,side=side)


def ref(i,values):
    return dict(time=i*m.o.FIVE,kind=2,settled=values)


def stream(items,shifted=False):
    grid = [i*m.o.FIVE for i in range(20)]
    ts = [dict(event=k,symbol=s,draw=0,i=i,time=grid[i],score=score,last=j,legs=[dict(j=j)])
          for k,s,i,j,score in items]
    return dict(rows=m.policy.shadow.seat.messages(ts,set(),grid),shifted=shifted)


def test_signal_before_funding_and_rank_rolls_even_when_quoted_after_boundary(tmp_path):
    exe = m.build(tmp_path)
    sources = [tick(1,"A",.001),ref(1,{"A":2,"B":-1}),
               signal(3,"long","A"),signal(3,"prior","B"),tick(3,"A",-.002),ref(3,{"A":-5,"B":0}),
               signal(4,"short","A",-1),signal(4,"missing","B"),tick(4,"B",0),
               signal(5,"zero","B"),signal(6,"again","B")]
    streams = dict(all=stream([("long","A",4,8,2),("prior","B",4,7,1),("missing","B",5,9,2),
                                ("short","A",5,6,1),("zero","B",6,10,1),("again","B",7,12,1)]))
    result = m.run(exe,sources,streams)
    tickets = result["tickets"]
    assert tickets["long"]["payer"] and tickets["long"]["rank"]["excluded"]=="B"
    assert tickets["short"]["payer"] and tickets["short"]["rank"]["excluded"]=="A"
    assert "rate" not in tickets["missing"] and tickets["zero"]["rate"]==0
    assert not tickets["zero"]["payer"] and not tickets["missing"]["payer"]
    assert result["status"]["all"]==dict(long="funded",prior="excluded",short="excluded",
                                          missing="virtual",zero="busy",again="busy")
    assert m.prefix(exe,sources,streams,result,4*m.o.FIVE)==4


def test_shifted_control_uses_original_gate_with_separate_occupancy_and_release(tmp_path):
    exe = m.build(tmp_path)
    sources = [tick(2,"ETH",.001),tick(2,"A",-.002),tick(2,"B",.001),
               signal(5,"a","A"),signal(5,"b","B"),signal(5,"e","ETH"),signal(6,"f","ETH")]
    streams = dict(all=stream([("a","A",6,7,3),("b","B",6,10,2),("e","ETH",6,8,1),("f","ETH",7,9,1)]),
                   random1=stream([("e","ETH",1,7,1),("a","A",6,8,3),("b","B",6,10,2),
                                   ("f","ETH",7,9,1)],True))
    result = m.run(exe,sources,streams)
    assert result["status"]["all"]==dict(a="virtual",b="funded",e="full",f="funded")
    assert result["status"]["random1"]==dict(e="funded",a="virtual",b="full",f="funded")
    assert m.prefix(exe,sources,streams,result,6*m.o.FIVE)==4
