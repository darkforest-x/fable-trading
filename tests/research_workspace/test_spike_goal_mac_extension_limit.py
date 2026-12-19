from itertools import combinations
from math import prod

import pytest

from yoyo.research_workspace.spike_goal import mac_extension_limit as m


def test_terminal_requires_full_settlement_and_is_invariant_to_order():
    weeks = [dict(end=x) for x in (2000,20000,3000,1100)]
    a = m.requirements(weeks,132000.)
    assert a==m.requirements(weeks[::-1],132000.) and a["minimum"]==3
    for k,v in enumerate(a["ceilings"]):
        expected = max(1000*prod(x["end"]/1000 for x in sub) for sub in combinations(weeks,k))
        assert v==pytest.approx(expected)
    assert m.requirements(weeks[:2],40000.)["minimum"] is None


def test_inconsistent_totals_and_boundary_ambiguity_fail():
    for amount,total in ((1100,1050),(100000,100000),(950,950)):
        with pytest.raises(AssertionError):
            m.requirements([dict(end=amount)],total)
