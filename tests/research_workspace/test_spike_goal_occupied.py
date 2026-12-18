from itertools import combinations

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import concurrency, occupied as x


def parent(sym, n, i, j, net, price=100., first=None):
    def leg(end, value):
        return dict(j=end, gross=value, net=value, fees=0., friction=0., funding=0.)
    left = leg(j,net) if first is None else leg(*first)
    return dict(symbol=sym, event=str(n), i=i, last=j, risk=2., price=price, side=1, score=60,
                model="M1-C", net_r=net, legs=[left,leg(j,2*net-left["net"])])


def test_maxima_of_incompatible_histories_are_conservative():
    states = {}
    x.join(states,(1,),(990.,1010.))
    x.join(states,(1,),(1001.,975.))
    assert states == {(1,):(1001.,1010.)}
    assert x.retire(states,[{},dict(last=9)],9,[0.,.2]) == {():(1203.,)}


def test_overlapping_symbol_overlap_survives_expiry_of_one_leg():
    grid = np.arange(8)
    market = {s:(np.array([100.,100.,105.,100.,106.,103.,100.,100.]),np.zeros(8)) for s in "ABC"}
    group = [parent("A",1,0,4,2.,first=(2,1.)), parent("B",2,0,5,-1.),
             parent("A",3,1,5,4.),parent("C",4,1,5,2.),parent("B",5,2,6,3.,105.),
             parent("A",6,2,6,3.,105.),parent("A",7,4,7,1.,106.),parent("C",8,5,7,-2.,103.)]
    result = x.ceiling(group,market,grid)
    assert result["upper"] < concurrency.ceilings(group,market,grid)["upper"]
    for n in range(len(group)+1):
        for sub in combinations(group,n):
            account = x.c.allocate(sub,market,grid)
            assert account["end"] <= result["upper"]
    assert x.ceiling([],market,grid)["upper"] == 1000.


def test_same_clock_release_and_opportunity_cost():
    grid = np.arange(5)
    market = {"A":(np.ones(5)*100,np.zeros(5))}
    group = [parent("A",1,0,2,1.),parent("A",2,1,4,2.),parent("A",3,2,4,2.)]
    # The first and third may compound. The second cannot be held with either.
    assert x.ceiling(group,market,grid)["upper"] == pytest.approx(1000.*1.01*1.02,abs=1e-7)
