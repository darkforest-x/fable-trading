import pytest

from yoyo.research_workspace.spike_goal import local_weekly as w


def order(k,score=45,**kwargs):
    base = dict(event=k,draw=0,symbol="X",time=5000000,side=1,i=3,end_i=8,price=10.,stop=9.,
                targets=[11.,12.],last=4,risk=1.,legs=[dict(j=4,net=1.)],score=score,net_r=1.)
    return dict(base,**kwargs)


def test_equal_terms_keep_highest_score_then_event_name():
    b = dict(tickets=[order("d",50),order("b",50),order("a"),order("c",stop=8.),order("a",draw=1)])
    chosen,aliases = w.plan(b)
    assert chosen=={"b":5000000-w.o.FIVE,"c":5000000-w.o.FIVE}
    assert aliases=={"d":"b","a":"b"}
    w.verify_aliases(dict(tickets=[]),b,aliases,{})


def test_payoff_cannot_select_alias_and_disagreement_is_an_error():
    b = dict(tickets=[order("old",net_r=2.),order("first",60)])
    _,aliases = w.plan(b)
    assert aliases=={"old":"first"}
    with pytest.raises(AssertionError):
        w.verify_aliases(dict(tickets=[]),b,aliases,{})
