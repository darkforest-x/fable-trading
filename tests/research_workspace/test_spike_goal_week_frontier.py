from itertools import combinations
import math

import pytest

from yoyo.research_workspace.spike_goal import week_frontier as f


def test_weeks_against_all_prior_subsets():
    rows = [dict(peak=p,end=e) for p,e in [(5500.,2500.),(9000.,3200.),(1000.,1000.),(16000.,4600.)]]
    r = f.frontier(rows)
    for n,limit in enumerate(r["limits"]):
        brute = max(row["peak"]*math.prod(q["end"]/1000. for q in choice)
                    for i,row in enumerate(rows) for k in range(n+1) for choice in combinations(rows[:i],k))
        assert limit==pytest.approx(brute)
    assert r["minimum_profitable_prior_weeks"]==2


def test_future_winners_cannot_fund_past_peak():
    r = f.frontier([dict(end=1000.,peak=92000.),dict(end=2000.,peak=2200.)])
    assert r["peak"]==92000. and r["minimum_profitable_prior_weeks"] is None
    assert f.frontier([])["limits"]==[1000.]
