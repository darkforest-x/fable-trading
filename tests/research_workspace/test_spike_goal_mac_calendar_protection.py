import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_calendar_protection as m


def setup_case():
    def ticket(event,s):
        def leg(k,j):
            return dict(j=j,gross=0.,net=-.1,funding=0.,key=f"{event}/{k}")
        return dict(i=0,last=3,end_i=5,price=100.,risk=2.,stop=98.,side=1,
                    symbol=s,event=event,legs=[leg(0,1),leg(1,3)])
    rows = [ticket("a","A"),ticket("copy","A"),ticket("b","B"),ticket("c","C")]
    prices = {s:(np.array([200.,102.,104.,106.,109.,500.]),np.array([50.,99.,99.,99.,98.,99.]))
              for s in "ABC"}
    market = {s:(np.full(6,100.),np.zeros(6)) for s in prices}
    account = dict(end=1000.,highest=1000.,trades=1,win=0,max_dd=.0,accepted=[{"event":"a"}])
    return rows,market,prices,dict(calendar=account,expanded=account)


def test_nested_rosters_obey_two_seats_same_symbol_and_protection():
    rows,market,prices,actual = setup_case()
    result = m.limits(rows,{"a","copy"},actual,market,prices)
    for role,count in (("calendar",1),("expanded",2)):
        assert result[role]["both"]["ceiling"]==pytest.approx(1000*(1+.005*8.9)**count)
        assert result[role]["first_fixed"]["ceiling"]==pytest.approx(1000*(1+.005*5.4)**count)
    assert result["calendar"]["both"]["n"]==2 and result["expanded"]["both"]["n"]==4


def test_mismatched_paid_membership_or_duplicate_key_fails():
    rows,market,prices,actual = setup_case()
    with pytest.raises(AssertionError):
        m.limits(rows,{"b"},actual,market,prices)
    with pytest.raises(AssertionError):
        m.limits(rows+rows[:1],{"a"},actual,market,prices)
