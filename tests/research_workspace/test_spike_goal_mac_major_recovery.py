from yoyo.research_workspace.spike_goal import mac_major_recovery as m


def test_no_birth_no_carry_and_no_revised_sweep_at_daily_boundary():
    leader = m.MAJORS[1]
    day = 10*m.p.DAY
    value = dict(key="box",origin=1,ready=0)
    feed = {(leader,day):{"V4.2":value}}
    assert not m.visible(feed,leader,day)
    assert m.visible(feed,leader,day+m.o.FIVE)==["V4.2"]
    assert not m.visible(feed,leader,day+m.p.DAY)
    for field in value:
        feed[leader,day-m.p.DAY] = {"V4.2":dict(value,**{field:"different"})}
        assert not m.visible(feed,leader,day)
    feed[leader,day-m.p.DAY] = {"V4.2":value}
    assert m.visible(feed,leader,day)==["V4.2"]


def test_both_leaders_one_candidate_no_native_duplicate_or_shadow_draw():
    day = 10*m.p.DAY
    feed = {(s,day):{"V4.2":dict(key=s)} for s in m.MAJORS}
    at = day+m.o.FIVE
    t = dict(i=1,time=at+m.o.FIVE,event="Weekly/V3/X",symbol="X",side=1,draw=0)
    items = [t,dict(t,draw=1),dict(t,side=-1,event="Weekly/V3/S"),
             dict(t,symbol=m.MAJORS[1],event="Weekly/V3/E"),dict(t,event="Other/V4.2/X")]
    proof = m.evidence(items,feed,[at])
    assert len(proof)==4
    assert [k for k,v in proof.items() if v["keep"]]==[t["event"]]
    assert set(proof[t["event"]]["leaders"])==set(m.MAJORS)
    assert proof["Weekly/V3/E"]["native"]==["V4.2"]
    assert not m.evidence([t],feed,[at])[t["event"]]["native"]
