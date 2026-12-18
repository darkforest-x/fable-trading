from yoyo.research_workspace.spike_goal import week_first as study


def t(at,origin,model="M1-C",draw=0):
    return dict(event="V3/ETH/week/"+model+"/"+str(origin),symbol="ETH",model=model,
                draw=draw,time=at*1000)


def test_selection_keeps_first_seen_identity_on_every_prefix():
    left = [t(3600,900),t(4500,1800),t(4500,2700)]
    right = [t(2400,1200),t(4500,2100),t(4800,3000),t(5100,3000,"M1-A")]
    full = study.select(left,right)
    assert [s for at,s,k in full.values()]==[1,0,0,1]
    for at in (2400,3599,3600,4500,4800,5100):
        clip = [[r for r in rows if r["time"]<=at*1000] for rows in (left,right)]
        assert study.select(*clip)=={k:v for k,v in full.items() if v[0]<=at*1000}


def test_draws_follow_the_winning_source_even_if_event_id_matches():
    def book(at):
        return dict(tickets=[t(at,900),t(1500,900,draw=1)],alternative=[t(at,900)])
    left,right = book(4500),book(3600)
    _,joined,picks,labels = study.assemble(left,right)
    assert joined==right and list(picks.values())==[1] and list(labels.values())==["first5"]
