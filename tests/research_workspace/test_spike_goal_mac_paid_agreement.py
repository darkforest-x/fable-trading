import pytest

from yoyo.research_workspace.spike_goal import mac_paid_agreement as m


def test_one_vote_per_shadow_and_no_carry_into_the_next_close(tmp_path):
    def vote(at,key,name):
        return dict(event=key,time=at,policy=name)
    rows = [vote(10,"x","first"),vote(10,"x","first"),vote(10,"x","second"),
            vote(20,"z","first"),vote(20,"y","second"),vote(10,"w","first")]
    assert m.confirm(m.build(tmp_path),rows)=={"x":2,"z":1,"y":1,"w":1}


def test_equal_display_names_do_not_identify_an_economic_quote():
    row = dict(symbol="ETH",time=100,end_i=10,side=1,price=80.,stop=75.,targets=[85.,90.],event="base")
    other = dict(row,event="wide",targets=[85.,95.])
    index = m.representatives([row,other])
    assert index[m.chain.cc.contract(dict(row,event="renamed"))]=="base"
    assert index[m.chain.cc.contract(dict(other,event="base"))]=="wide"
    with pytest.raises(AssertionError):
        m.representatives([row,dict(row,event="alias")])


def test_source_counts_are_fixed_before_shifted_control_admission(monkeypatch):
    def collect(rows,alt,market,grid):
        return [t["time"] for t in rows]
    monkeypatch.setattr(m.chain.fv,"value",collect)
    groups = dict(all=[dict(event="A",time=30),dict(event="B",time=40)],
                  random2=[dict(event="B",time=20),dict(event="A",time=10)])
    r = m.chronological(groups,{"A":2,"B":1},{},{},[])
    assert r["all"]==dict(union=[30,40],shared=[30])
    assert r["random2"]==dict(union=[20,10],shared=[10])
