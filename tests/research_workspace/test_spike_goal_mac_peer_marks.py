from yoyo.research_workspace.spike_goal import mac_peer_marks as m


def test_closed_peers_explicit_clocks_and_score_ties(tmp_path):
    market = {k:([10,10,9,11,9,8],) for k in ("A","B","C","D")}
    def opened(key,symbol,i,score=1,side=1):
        return i,2,key,dict(symbol=symbol,time=i,side=side,entry=market[symbol][0][i],score=score)
    def signal(k,clock):
        return clock,1,k,dict(symbol="A",side=1,signal=clock)
    entries = [opened("a","A",0),opened("b","B",0),opened("c","C",0,side=-1),
               opened("d","D",1),opened("b1","B",2),opened("b2","B",2,3)]
    seq = [*entries,signal("s0",0),signal("s1",2),signal("s2",3),signal("s3",4),
           (3,0,"d",None),(4,0,"b2",None)]
    requests,proofs = m.stream(seq,market)
    assert proofs["s0"]["peers"]==[]
    assert proofs["s1"]["peers"]==["b","d"]
    assert proofs["s2"]["positive"]==["b2"]
    assert proofs["s3"]["peers"]==["b1"] and proofs["s3"]["positive"]==[]
    assert m.pace.native.invoke(m.build(tmp_path),list(requests.values()))==[False,False,True,False]
    mutated = [e for e in seq if e[0]<4]+[(5,0,"b2",None)]
    assert m.stream(mutated,market)[1]["s2"]==proofs["s2"]


def test_mixed_short_tie_is_not_a_majority(tmp_path):
    rows = [dict(symbol=s,side=-1,time=1,entry=10,close=p) for s,p in (("BTC",9),("ETH",11))]
    queries = [dict(symbol="A",side=-1,signal=2,peers=r) for r in (rows,rows[:1],[])]
    assert m.pace.native.invoke(m.build(tmp_path),queries)==[False,True,False]
