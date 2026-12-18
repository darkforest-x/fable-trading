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


def test_binary_units_keep_every_entry_stop_target_and_exact_tick():
    import pandas as pd
    import pytest
    price = 90750.1
    t = dict(entry=price,stop=89000.1111111,target_price=92000.3333333,side=1,risk=price-89000.1111111)
    frame = pd.DataFrame(dict(close=[price]))
    grid,(order,),tick,scale = w.cap.binary_book(frame,[t],7)
    assert tick/scale==1.e-7 and grid.iloc[0,0]/scale==price
    for k in ("entry","stop","target_price"):
        assert order[k]/scale==t[k] and order[k]/tick==round(1e7*t[k])
    assert abs(order["risk"]/scale-t["risk"])<1.e-9
    with pytest.raises(AssertionError):
        w.cap.binary_book(frame,[dict(t,stop=89000.11111111)],7)
