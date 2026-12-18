import pytest

from yoyo.research_workspace.spike_goal import mac_payoff as study


@pytest.mark.parametrize("side",[-1,1])
def test_symmetric_midpoint_loses_room_after_execution_costs(side):
    near = study.coverage(100,side,100-side,100+side)
    assert near["valid"] and not near["keep"]
    assert near["reward"]==pytest.approx(1-.10-(100+side)*.0002)
    assert near["risk"]==pytest.approx(1+(200-side)*.001)
    assert study.coverage(100,side,100-side,100+side*2)["keep"]
    assert not study.coverage(100,side,100+side,100+side*2)["keep"]


def test_same_origin_clock_uses_archived_pick_and_namespaces():
    def batch(value):
        return [dict(period="winter",rows=[dict(event="e",model="M1-C",close=value,levels=[1,2,3]),
                                         dict(event="e",model="M1-C",close=0,skip="repeat")])]
    feeds = batch(7),batch(8),[batch(9),batch(10)],{"winter":{"e":1}}
    ids = {"e","Mac15/e","Weekly/e"}
    got = study.reference("winter",feeds,ids)
    assert {k:v["close"] for k,v in got.items()}=={"e":7,"Mac15/e":8,"Weekly/e":10}


def test_next_quote_has_no_vote_in_coverage():
    row = dict(event="e",model="M1-C",symbol="A",score=65,close=100,t=0,side=1,
               stop=99,mid=102,target=103,levels=[99,102,103],entry_time=300000)
    decisions = []
    for quote in [99.1,101.9]:
        feeds = ([dict(period="w",rows=[dict(row,entry=quote)])],[],[],{})
        ticket = dict(row,draw=0,price=quote,time=300000,i=1,targets=[102,103])
        book = dict(tickets=[ticket,dict(event="x",draw=0,model="M2-A")])
        gates,other = study.decisions("w",book,{"A":([100,quote],)},[0,300000],feeds)
        assert other=={"x"} and gates["e"]["keep"]
        decisions.append(gates)
    assert decisions[0]==decisions[1]
