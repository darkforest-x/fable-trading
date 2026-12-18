from yoyo.research_workspace.spike_goal import mac_union as u


def quote(event,at,model="M1-A"):
    return [dict(event=event,draw=i,matches=2,i=at+i,model=model,symbol="X",side=1,score=45,time=at*u.o.FIVE,
                 price=10.,stop=9.,targets=[11.,12.],end_i=6,last=4,risk=1.,net_r=1.,legs=[dict(j=4,net=1.)])
            for i in range(3)]


def test_earlier_identical_contract_wins_but_later_same_origin_keeps_its_clock():
    start = dict(tickets=quote("Weekly/V3/a",1),alternative=[])
    extra = dict(tickets=quote("V3/a",2)+quote("V4/copy",1)+quote("V3/warning",3,"M2-D"),alternative=[])
    book,info = u.merge(start,extra)
    assert info["copies"]=={"V4/copy":"Weekly/V3/a"}
    assert info["added"]==["Mac15/V3/a"]
    assert [t["draw"] for t in book["tickets"]]==[0,1,2,0,1,2]


def test_distinct_labels_at_same_price_cannot_produce_extra_capacity():
    start = dict(tickets=[],alternative=[])
    extra = dict(tickets=quote("V3/b",1)+quote("V3/a",1),alternative=[])
    book,info = u.merge(start,extra)
    assert len(book["tickets"])==3 and info["aliases"]=={"V3/b":"V3/a"}
