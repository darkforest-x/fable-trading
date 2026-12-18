from yoyo.research_workspace.spike_goal import waves_pooled as w


def test_deduplication_uses_visible_priority_across_draws():
    first = dict(event="V3/first",i=30,time=300,end_i=50,price=5,stop=4,targets=[6,7],symbol="A",
                 score=60,draw=0,side=1,matches=2)
    other = dict(first,event="V4.2/older",score=80)
    rows = [dict(t,draw=j,i=t["i"]+j,time=t["time"]+10*j,net_r=r)
            for j in (0,1,2) for t,r in ((first,10),(other,-5))]
    duplicates,groups = w.lists(rows)
    assert duplicates=={"V3/first":"V4.2/older"}
    assert all([t["event"] for t in group]==["V4.2/older"] for group in groups.values())
    assert w.lists([dict(t,net_r=-t["net_r"]) for t in rows[::-1]])[0]==duplicates


def test_non_matching_later_review_is_a_new_contract():
    row = dict(event="V3/first",i=30,time=300,end_i=50,price=5,stop=4,targets=[6,7],symbol="A",
               score=60,draw=0,side=1,matches=0)
    duplicates,groups = w.lists([row,dict(row,event="V3/other",time=310,i=31)])
    assert not duplicates and len(groups["all"])==2 and groups["matched"]==[]
