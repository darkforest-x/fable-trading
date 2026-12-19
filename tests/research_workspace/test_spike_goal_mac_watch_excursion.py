from math import prod

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_watch_excursion as m


@pytest.mark.parametrize("side",[1,-1])
def test_favorable_extreme_starts_after_quote_and_only_favorable_funding_counts(side):
    def leg(k,j):
        return dict(key="x/"+str(k),j=j,gross=0.,net=-1.,funding=0.)
    ticket = dict(side=side,i=0,last=2,end_i=3,price=100.,risk=2.,legs=[leg(1,2),leg(0,1)])
    moves = np.array([90.,2.,4.,8.,70.])
    prices = np.full(5,100.)
    rates = side*np.array([-.9,.03,-.01,-.02,-.9])
    h,s,b = m.envelopes(ticket,prices,rates,100+moves,100-moves)
    assert h==pytest.approx(.0025*(1.9+4.9))
    assert s==pytest.approx(.0025*(1.9+10.9))
    assert b==pytest.approx(.0025*(10.9+10.9))


def test_envelope_dominates_overlapping_returns_and_rejects_negative_credits():
    r = [.1,.2,.04]
    assert m.compound(r)==pytest.approx(1000*prod(1+v for v in r))
    assert m.compound(r)>=1000+100+1000*.2+1100*.04
    assert m.compound([])==1000.
    with pytest.raises(AssertionError):
        m.compound([-.1])
