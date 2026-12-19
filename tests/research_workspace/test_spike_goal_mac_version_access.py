from itertools import combinations
from math import prod

import pytest

from yoyo.research_workspace.spike_goal import mac_version_access as m


def test_partition_uses_only_the_original_engine_and_keeps_order():
    rows = [dict(event=k) for k in ("V4.2/S","H4/V3/VVV","M5/V4.2-both/B","Weekly/V3/ETH")]
    assert m.partition(rows)=={"full":rows,"V3":rows[1::2],"V4.2":rows[::2]}
    with pytest.raises(AssertionError):
        m.partition(rows+rows[:1])
    for k in ("no-tag","V3/V4.2/B","V4.20/S","V3/V3/S"):
        with pytest.raises(ValueError):
            m.family(k)


def test_expiry_blocks_allow_a_flat_boundary_and_reject_overlap():
    a,b,c = [dict(i=i,last=j,end_i=z) for i,j,z in [(1,5,6),(2,6,6),(6,8,9)]]
    assert list(m.blocks([c,a,b]))==[(6,[a,b]),(9,[c])]
    with pytest.raises(AssertionError):
        list(m.blocks([a,dict(c,i=5)]))
    with pytest.raises(AssertionError):
        list(m.blocks([dict(b,last=7)]))


def test_minimum_other_version_access_matches_all_subsets_including_absent_weeks():
    def input_row(factors):
        rows = [dict(expiry=i,end=m.c.CAPITAL*q) for i,q in enumerate(factors) if q!=1]
        return dict(end=m.c.CAPITAL*prod(factors),weekly=dict(weeks=rows))
    left = [1,2,1,2,2]
    full = [5,3,1.2,4,2.5]
    result = m.budget.necessary(input_row(left),input_row(full))
    best = [max(1000*prod(full[i] if i in use else left[i] for i in range(5))
                for use in combinations(range(5),n)) for n in range(6)]
    assert result["ceilings"]==pytest.approx(best)
    assert result["required"]==next(i for i,v in enumerate(best) if v>100000)
    assert m.budget.necessary(input_row(left),input_row(left))["required"] is None
