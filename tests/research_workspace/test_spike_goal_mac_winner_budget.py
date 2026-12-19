from itertools import combinations
from math import exp

import numpy as np

from yoyo.research_workspace.spike_goal import mac_winner_budget as m


def test_all_counts_match_enumeration_of_intervals():
    rng = np.random.default_rng(143)
    for size in range(10):
        rows = []
        for k in range(size):
            a = int(rng.integers(6))
            rows.append((a,a+int(rng.integers(1,5)),int(rng.integers(3)),k,rng.random()))
        funded = set(range(0,size,2))
        got = m.curves(rows,funded)
        expected = np.zeros((2,size+1))
        for n in range(size+1):
            for group in combinations(rows,n):
                for i in range(10):
                    live = [s for a,b,s,k,w in group if a<=i<b]
                    if len(set(live))!=len(live) or len(live)>2:
                        break
                else:
                    missing = sum(k not in funded for a,b,s,k,w in group)
                    gain = sum(w for a,b,s,k,w in group)
                    for idx,cost in enumerate([n,missing]):
                        expected[idx,cost:] = np.maximum(expected[idx,cost:],gain)
        assert np.allclose(got,expected[:,:got.shape[1]])
        assert np.allclose(got[:,-1],expected[:,-1])


def test_temporary_gains_can_size_later_winners_even_when_the_parent_loses():
    items = [dict(i=i,last=z,event=k,symbol=s,net_r=r,score=60)
             for i,z,k,s,r in [(0,3,"a","X",-1),(1,4,"b","Y",1),(3,4,"c","X",1)]]
    paths = dict(a=np.array([0.,.4,.5,0.]),b=np.array([0.,.1,.3,.1]),c=np.array([0.,.2]))
    rows,allowance,largest = m.credits(items,paths)
    assert np.isclose(largest,1.4)
    assert np.isclose(exp(allowance),1.5)
    assert np.isclose(exp(rows[0][-1]),1.14)
    assert np.isclose(exp(rows[1][-1]),1+.2*(1+1.4*.2))
    assert exp(sum(t[-1] for t in rows))>=1.+1.4*.1+.2*(1.+1.4*.3)
    assert m.threshold(m.curves(rows,{"b"})[1],allowance)["minimum"] is None


def test_budget_stops_only_below_target_and_distinguishes_peak():
    line = np.log([1.,30.,95.,120.])
    assert m.threshold(line,0.)["minimum"]==3
    assert m.threshold(line,np.log(1.2))["minimum"]==2
    assert m.threshold(line[:2],0.)["minimum"] is None
    assert m.threshold(np.log([101.]),0.)["previous_ceiling"] is None
