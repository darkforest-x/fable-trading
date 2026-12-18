from yoyo.research_workspace.spike_goal import after_m1 as w


def obs(event,model,n,*,symbol="ETH",end=100,score=55,side=1,draw=0):
    return dict(event=event,model=model,score=score,side=side,symbol=symbol,time=n*w.o.FIVE,end_i=end,
                draw=draw,i=n,price=10.,stop=9.,targets=[11.,12.])


def test_real_quote_must_precede_admission_and_not_cross_expiries():
    a = [obs("a","M1-C",3),obs("other","M1-A",4,symbol="BTC"),obs("short","M1-D",5,side=-1),
         obs("late","M1-C",6),obs("random","M1-A",7,draw=1)]
    b = [obs("same","M2-A",3),obs("after","M2-A",4),obs("four","M4-A",6),obs("new","M2-A",8),
         obs("expired","M2-A",80,end=200),obs("wrong","M1-C",5),obs("control","M2-A",5,draw=2)]
    links = w.links(a,b)
    assert links==dict(after="a",four="a",new="late")
    for n in range(10):
        early = lambda group:[t for t in group if t["time"]<=n*w.o.FIVE]
        assert w.links(early(a),early(b))=={t["event"]:links[t["event"]] for t in early(b) if t["event"] in links}


def test_copies_and_same_key_different_terms():
    a = dict(tickets=[obs("a","M2-A",4)],alternative=[])
    b = dict(tickets=[obs("copy","M2-A",4),obs("copy","M2-A",8,draw=1),obs("a","M2-A",7)],alternative=[])
    added,copies = w.extend(a,b,dict(a="parent",copy="parent"))
    assert copies=={"copy":"a"}
    assert [r["event"] for r in added["tickets"]]==["a","Weekly/a"]


def test_displacement_matters():
    def ledger(**tickets):
        return dict(end=1000+sum(tickets.values()),accepted=[dict(event=k,net=v) for k,v in tickets.items()])
    e = w.effect(ledger(a=3,b=10),ledger(a=2,c=1,d=5),{"d"})
    assert e["delta"]==-5 and e["net"]==5 and e["lost"]==10 and e["resized"]==-1 and e["freed"]==1
