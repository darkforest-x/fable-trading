from itertools import combinations
from math import prod

import pytest
from yoyo.research_workspace.spike_goal import mac_long_budget as m


def record(k):
    return dict(end=1000*prod(k.values()),weekly=dict(weeks=[dict(expiry=j,end=1000*v) for j,v in k.items()]))


def test_compounded_budget_matches_all_small_subsets_with_one_flat_week():
    low,high = {1:2,3:4,4:2},{1:3,2:5,3:4,4:3}
    r = m.necessary(record(low),record(high))
    assert r["required"]==2
    for n,v in enumerate(r["ceilings"]):
        brute = max(1000*prod(high[j] if j in allow else low.get(j,1) for j in high)
                    for allow in combinations(high,n))
        assert v==pytest.approx(brute)
    assert m.necessary(record({}),record({1:1}))["required"] is None
    with pytest.raises(AssertionError):
        m.necessary(record({1:2}),record({1:1}))


def test_direction_needs_no_trade_results():
    seq = [dict(event=e,side=s,draw=d) for e,s in (("a",1),("b",-1)) for d in (0,1,2)]
    assert m.eligible(seq)=={"a"}
    seq[4]["side"] = 1
    with pytest.raises(AssertionError):
        m.eligible(seq)
