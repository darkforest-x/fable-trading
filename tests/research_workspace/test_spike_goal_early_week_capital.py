from yoyo.research_workspace.spike_goal import early_week_capital as w


def rows(origin,at,model="M2-A"):
    event = f"V3/ETH/week/{model}/{origin}"
    return [dict(period="winter",rows=[dict(arm="V3",model=model,side=1,event=event,symbol="ETH",
        t=at*1000,entry_time=(at+300)*1000,entry=10.,levels=[9.,11.,12.])])]


def test_first_selection_not_affected_by_later_confirmation():
    first = rows(1200,2400)
    assert w.plans([[],first],"winter")==w.plans([rows(900,2700),first],"winter")
    same = w.plans([rows(900,2700),rows(1200,2700)],"winter")[0]
    assert len(same)==1 and same[0]["source"]==0


def test_non_executable_first_quote_cannot_block_a_second():
    r = rows(1200,2400)
    r[0]["rows"][0]["levels"][1] = 10.000000001
    selected,excluded = w.plans([rows(900,2700),r],"winter")
    assert len(excluded)==1 and excluded[0]["source"]==1
    assert len(selected)==1 and selected[0]["source"]==0
    assert not w.plans([rows(900,2700,"M2-D"),[]],"winter")[0]
