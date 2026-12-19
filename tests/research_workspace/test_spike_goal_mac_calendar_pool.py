import itertools
from math import prod

import pytest

from yoyo.research_workspace.spike_goal import mac_calendar_pool as m


def test_budget_is_exact_for_finished_blocks_and_never_compounds_open_peaks():
    blocks = [dict(original=.95,kept=1.4,free=2.,peak=7.),
              dict(original=1.5,kept=1.5,free=1.7,peak=1.8),
              dict(original=.8,kept=1.,free=1.5,peak=3.)]
    for field in ("original","kept"):
        curves = m.requirement(blocks,field,target=5000.)
        for k in range(len(blocks)+1):
            choices = list(itertools.combinations(range(len(blocks)),k))
            def amount(indices,n):
                return 1000.*prod(t["free" if j in indices else field] for j,t in enumerate(blocks[:n]))
            ends = [amount(s,len(blocks)) for s in choices]
            peaks = [amount(s,j)*v["peak"] for s in choices for j,v in enumerate(blocks)]
            assert curves["terminal"]["maxima"][k]==pytest.approx(max(ends))
            assert curves["peak"]["maxima"][k]==pytest.approx(max(peaks))
        assert curves["peak"]["minimum"]==0
        assert curves["peak"]["maxima"][-1]==pytest.approx(10200.)


def test_strict_goal_and_free_partial_block():
    blocks = [dict(original=1.,free=2.,peak=2.),dict(original=1.,free=2.,peak=2.)]
    equal = m.requirement(blocks,"original",4000.)
    assert equal["terminal"]["minimum"] is None and equal["peak"]["minimum"] is None
    below = m.requirement(blocks,"original",3999.)
    assert below["terminal"]["minimum"]==2 and below["peak"]["minimum"]==1
