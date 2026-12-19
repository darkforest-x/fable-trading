from itertools import product

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_second_limit as m


def test_forced_first_takes_priority_even_when_its_quote_loses():
    ts = [dict(i=0,last=1,symbol=s,event=s,score=k) for k,s in enumerate("AB")]
    paths = [np.array([-.002,.2]),np.array([-.001,-.1])]
    result,ids = m.solve(ts,paths,[[.5],[.5]])
    assert ids==[1,0] and result["end"]==pytest.approx(1099.8)
    with pytest.raises(AssertionError):
        m.verify(ts,[0])
    with pytest.raises(AssertionError):
        m.solve(ts,paths,[[.5],[3.]])


@pytest.mark.parametrize("seed",range(8))
def test_second_option_matches_all_skip_bits_and_releases(seed):
    rng = np.random.default_rng(seed)
    specs = [("A",1,2),("A",1,3),("B",1,5),("C",2,5),("A",2,6),
             ("D",4,5),("B",5,7),("A",6,7),("B",7,9)]
    ts = [dict(i=i,last=z,symbol=s,event=str(k),score=int(rng.integers(0,4)))
          for k,(s,i,z) in enumerate(specs)]
    paths = [np.r_[-.0005,rng.uniform(-.05,.06,t["last"]-t["i"])] for t in ts]
    result,ids = m.solve(ts,paths,[np.full(len(p)-1,.5) for p in paths])
    m.verify(ts,ids)
    best = 0.
    for mask in product([False,True],repeat=len(ts)):
        selected,bases = [],{}
        for j in sorted(range(len(ts)),key=lambda k:m.order(ts[k])):
            t = ts[j]
            held = [h for h in selected if ts[h]["last"]>t["i"]]
            if held and (not mask[j] or len(held)==2 or ts[held[0]]["symbol"]==t["symbol"]):
                continue
            bases[j] = 1000.+sum(bases[h]*paths[h][min(t["i"],ts[h]["last"])-ts[h]["i"]] for h in selected)
            selected.append(j)
        best = max(best,1000.+sum(bases[h]*paths[h][-1] for h in selected))
    assert result["end"]==pytest.approx(best,abs=1.e-7)
