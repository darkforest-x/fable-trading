from yoyo.research_workspace.spike_goal import local_occupancy as oc


def order(key,i,end,score=1):
    return dict(event=key,symbol=key[0],i=i,last=end,score=score)


def test_older_full_then_same_bar_release_and_priority():
    a,b = order("A",1,4),order("B",2,10)
    c,d,e = order("C",3,9),order("D",4,7),order("E",4,8,2)
    rows = [a,b,c,d,e]
    account = dict(accepted=[a,b,e],skips=[["C","capacity"],["D","capacity"]])
    assert oc.partitions(rows,account)==dict(A="flat",B="one_open",C="older_full",D="tied_full",E="won_tie")


def test_same_symbol_and_future_mutation_are_distinct():
    t = order("A2",5,10)
    a = order("A1",2,6)
    assert oc.decision(t,[a])==("older_same",1)
    assert oc.decision(t,[dict(a,last=200,net_r=-3),order("F",11,50)])==("older_same",1)
    assert oc.decision(t,[dict(a,i=5)])==("tied_same",0)
    assert oc.decision(t,[dict(a,last=5)])==("available",0)
