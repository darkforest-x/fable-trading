import pytest
from yoyo.research_workspace.spike_goal import local_boxes_capital as b


def test_only_the_existing_pair_of_local_periods_is_supported():
    with pytest.raises(ValueError):
        b.reference("h1")


def test_no_duplicate_execution_on_new_event_identity():
    old = dict(symbol="A",time=100,end_i=20,side=1,price=9.,stop=8.,targets=[10.,11.],
               model="M1-C",event="old",draw=0)
    new = dict(old,event="new")
    other = dict(old,event="newer",price=9.1)
    book = dict(tickets=[new,dict(new,draw=1),other],reused=["new"])
    previous = dict(tickets=[old])
    assert b.audit(book,previous)==dict(common=1,native=1,unique=2)
    with pytest.raises(AssertionError):
        b.audit(dict(book,reused=[]),previous)
    with pytest.raises(AssertionError):
        b.audit(dict(book,tickets=[dict(other,model="M2-D")]),previous)
