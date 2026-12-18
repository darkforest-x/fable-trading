from yoyo.research_workspace.spike_goal import mac_add_two as m


def ticket(event,model="M1-C",score=45,at=12):
    return dict(event=event,model=model,score=score,i=at,time=at,symbol="ETH",price=10,stop=9,
                targets=[11,12],end_i=44,side=1,draw=0,net_r=2,legs=[dict(j=18,net=2)],last=18,risk=1)


def test_v3_matches_h4_funded_family():
    assert m.admission(ticket("V3/a"))
    assert m.admission(ticket("V3/b","M2-A"))
    for model in ("M4-A","M2-D","M3-A"):
        assert not m.admission(ticket("V3/x",model))
    assert not m.admission(ticket("V4.2/a"))


def test_existing_draw_precedes_alias_and_new_h2_uses_own_adverse_path():
    a = ticket("V3/a")
    b = ticket("V3/b",score=95)
    c = ticket("V3/a",at=13)
    d = ticket("V3/d",at=13,score=31)
    base = dict(tickets=[a,dict(a,draw=1,time=6)],alternative=[])
    extra = dict(tickets=[b,dict(b,draw=1,time=7),c,d],alternative=[b,c,d])
    book,info = m.merge(base,extra)
    assert info["copies"]=={"H2/V3/b":"V3/a"} and info["aliases"]=={"H2/V3/d":"H2/V3/a"}
    assert info["added"]==["H2/V3/a"]
    assert book["tickets"][:2]==base["tickets"]
    assert book["alternative"]==[dict(c,event="H2/V3/a")]
