"""Exhaust the optional subsets with separate signed marks and mandatory entries."""
from itertools import product

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_preserve_core as m


def rows(spec):
    return [dict(symbol=s,i=a,last=b,event=str(j),score=100-j) for j,(s,a,b) in enumerate(spec)]


@pytest.mark.parametrize("seed",range(12))
def test_optional_choices_against_all_subsets(seed):
    ts = rows([("A",1,4),("B",1,6),("D",2,3),("B",2,4),("C",3,6),
               ("B",4,7),("C",5,6),("X",6,7),("Y",6,8)])
    rng = np.random.default_rng(seed)
    paths = [np.r_[-.001,rng.uniform(-.07,.08,t["last"]-t["i"])] for t in ts]
    sizes = [np.full(len(v)-1,.55) for v in paths]
    must = {3,4,7}
    end,ids,_ = m.solve(ts,paths,sizes,must)
    assert must<=set(ids)
    best = 0.
    for mask in product((False,True),repeat=len(ts)):
        if not all(mask[k] for k in must):
            continue
        bases = {}
        for j,t in enumerate(ts):
            if not mask[j]:
                continue
            active = [k for k in bases if ts[k]["last"]>t["i"]]
            if len(active)==2 or any(ts[k]["symbol"]==t["symbol"] for k in active):
                break
            bases[j] = 1000+sum(v*paths[k][min(t["i"],ts[k]["last"])-ts[k]["i"]] for k,v in bases.items())
        else:
            best = max(best,1000+sum(v*paths[k][-1] for k,v in bases.items()))
    assert end==pytest.approx(best,abs=1e-8)


def test_earlier_pair_cannot_skip_required_loss_or_same_clock_fee():
    ts = rows([("A",1,3),("B",1,3),("C",1,3)])
    paths = [[-.001,0,.1],[-.001,0,.3],[-.001,0,-.1]]
    value,ids,_ = m.solve(ts,paths,[[.5,.5]]*3,{2})
    assert ids==[1,2] and value==pytest.approx(1200.1)
    with pytest.raises(ValueError):
        m.solve(ts,paths,[[.5,.5]]*3,{0,1,2})


def test_forced_orders_on_a_shared_coin_must_not_overlap():
    ts = rows([("B",1,3),("B",2,3)])
    with pytest.raises(ValueError):
        m.solve(ts,[[0,0,.1],[0,.1]],[[.5,.5],[.5]],{0,1})


def test_repeated_display_id_is_not_an_economic_duplicate():
    fixed = dict(event="a",symbol="X",i=2,time=2,end_i=10,score=66,side=1,draw=0,
                 price=100,stop=95,targets=[104,110])
    other = dict(fixed,i=1,time=1)
    joined,n = m.combine([fixed],[other,dict(fixed,event="b")],{"b"})
    assert n==1 and other["event"]=="a" and joined[0]==fixed
    assert joined[1]==dict(other,event="a#supplement")
    with pytest.raises(AssertionError):
        m.combine([fixed],[fixed],set())
