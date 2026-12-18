import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import desk_retry as d


def ticket(name, symbol, start, finish):
    leg = dict(j=finish,net=0,gross=0,fees=0,friction=0,funding=0)
    return dict(event=name,symbol=symbol,i=start,last=finish,model="M1-A",score=90,
                side=1,risk=1,price=100,net_r=0,draw=0,legs=[leg,leg])


def test_rejections_release_but_success_suppresses_later_even_after_exit():
    grid = np.arange(12)
    market = {s:(np.full(len(grid),100.),np.zeros(len(grid))) for s in "AB"}
    docs = [ticket("busy","A",0,4),ticket("f","A",1,3),ticket("f/retry/1","A",4,6),
            ticket("f/retry/2","A",7,8),ticket("next","A",8,10),ticket("other","B",3,4)]
    result = d.compare(docs[::-1],{},market,grid)
    assert result["added"]==["f/retry/1"]
    assert result["after"]["suppressed"]==["f/retry/2"]
    assert result["after"]["skips"]==[["f","busy"]]
    assert result["before"]["trades"]==3
    assert result["after"]["trades"]==4
    assert d.once(docs[:-2],market,grid)["suppressed"]==["f/retry/2"]


def test_repeated_review_needs_distinct_closed_times_and_unchanged_expiry():
    row = dict(t=1,score=80,symbol="X",event="e",levels=[1,2,3],
               entry_time=1+d.o.FIVE,expires=10*d.o.FIVE)
    later = dict(row,t=1+d.o.FIVE,entry_time=1+2*d.o.FIVE)
    assert [a["event"] for a in d.family_rows([later,row])["e"]]==["e","e/retry/1"]
    with pytest.raises(AssertionError):
        d.family_rows([row,row])
    with pytest.raises(AssertionError):
        d.family_rows([row,dict(later,expires=11*d.o.FIVE)])


def test_prescribed_pair_must_remain_clock_eligible():
    choices = d.Choices([[2,4],[3,5]])
    assert choices.choice([1,2,4],2,False).tolist()==[2,4]
    with pytest.raises(AssertionError):
        choices.choice([1,2,3],2,False)
