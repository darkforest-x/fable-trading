from itertools import product
from math import prod

import pytest

from yoyo.research_workspace.spike_goal import mac_all_spares as m


def test_access_limit_matches_every_subset_including_mandatory_loss_weeks():
    factors = [(.9,1.1),(1.3,1.4),(.5,.9),(1.1,1.1),(.8,1.2)]
    result = m.necessary(factors,1100.)
    for n,top in enumerate(result["maxima"]):
        best = max(m.c.CAPITAL*prod(v[j] for j,v in zip(mask,factors)) for mask in product((0,1),repeat=5)
                   if sum(mask)<=n)
        assert top==pytest.approx(best)
    assert result["minimum"]==next(k for k,x in enumerate(result["maxima"]) if x>1100.)
    assert m.necessary([(1.,2.)],2000.)["minimum"] is None
    assert m.necessary([(1.,3.)],999.)["minimum"]==0


def test_empty_payer_block_and_required_loss_cannot_be_skipped():
    assert m.optimize([],{},set())==(1.,[])
    a,b = [dict(event=s,symbol="X",score=0,i=0,last=1) for s in "ab"]
    paths = {"a":([0.,-.1],[.7]),"b":([0.,.1],[.7])}
    assert m.optimize([a,b],paths,{"a"})==(.9,[a])
    assert m.optimize([a,b],paths,set())==(1.1,[b])
