from yoyo.research_workspace.spike_goal import chart_pooled as cp


def ticket(event,score=5,**kw):
    return dict(dict(event=event,score=score,draw=0,i=10,time=500,symbol="ETH",side=1,
                     price=10.,stop=9.,targets=[11.,12.],end_i=104),**kw)


def test_no_receipt_or_control_can_change_alias_priority():
    a = ticket("V3/e",net_r=1.5)
    b = ticket("V4.2/e",8,net_r=-1)
    c = ticket("V4.2/e",80,draw=1)
    expected = {"V3/e":"V4.2/e"}
    assert cp.representatives([a,c,b])==expected
    assert cp.representatives([dict(c,score=-100),dict(b,net_r=3),dict(a,net_r=-5)])==expected


def test_only_same_economic_terms_collapse_even_at_equal_scores():
    rows = [ticket("V4.2/e"),ticket("V3/e"),ticket("V3/f",end_i=101),
            ticket("V3/g",stop=8.),ticket("V4.2-both/f",targets=[11.,13.])]
    assert cp.representatives(rows)=={"V4.2/e":"V3/e"}


def test_source_net_reconciles_including_empty_chart():
    rows = [dict(event="V4.2/x",net=-3),dict(event="V3/x",net=4)]
    result = cp.breakdown(dict(accepted=rows,end=cp.c.CAPITAL+1))
    assert result["V4.2-both"]==dict(n=0,net=0)
    assert result["V4.2"]==dict(n=1,net=-3)
