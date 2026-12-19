from itertools import combinations

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_switch_ceiling as m


def test_only_flat_switches_allow_a_whole_book_transfer():
    def fill(i,j):
        return dict(i=i,last=j)
    rows = [fill(2,6),fill(4,9),fill(9,10),fill(11,15),fill(12,16),fill(16,17)]
    def spans(cuts):
        return [(a,b,len(v)) for a,b,v in m.intervals(rows,cuts)]
    assert spans(None)==[(2,9,2),(9,10,1),(11,16,2),(16,17,1)]
    assert spans([0,5,10,15,20])==[(0,10,3),(10,20,3)]


def test_release_at_next_entry_uses_pre_fee_cash_and_preserves_negative_marks():
    rows = [dict(i=1,last=3,event="A"),dict(i=3,last=5,event="B")]
    ref = dict(accepted=[dict(event="A",equity=1000.,net=50.),dict(event="B",equity=1050.,net=-25.)],
               sampled_equity=np.array([1000.,999.,1100.,1049.,1040.,1025.]),end=1025.)
    a,b = m.segments(rows,ref,None)
    assert a.end==1.05 and a.peak==1.1 and b.end==1025/1050 and b.peak==1.
    group, = m.segments(rows,ref,[0,5])
    assert group.end==1.025 and group.peak==1.1


def test_interval_ceiling_agrees_with_exhaustive_subsets_and_never_rolls_open_profit():
    items = [m.Block(i,j,e,h,()) for i,j,e,h in [
        (0,5,.9,2.),(1,2,1.15,1.2),(2,4,1.1,1.12),(3,6,1.4,1.6),
        (6,9,1.25,1.3),(4,10,.88,2.5),(5,8,1.3,1.5)]]
    cash,highest = 1.,1.
    for n in range(len(items)+1):
        for path in combinations(sorted(items,key=lambda t:t.lo),n):
            if any(a.hi>b.lo for a,b in zip(path,path[1:])):
                continue
            total = 1.
            for t in path:
                highest = max(highest,total*t.peak)
                total *= t.end
            cash = max(cash,total)
    (end,chosen),(peak,high) = m.choose(items)
    assert end==pytest.approx(cash) and peak==pytest.approx(highest)
    assert chosen!=high
    assert m.choose([])==((1.,[]),(1.,[]))
