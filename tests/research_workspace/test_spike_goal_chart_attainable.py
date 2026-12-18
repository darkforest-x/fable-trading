"""Contrast the signed hull with exhaustive small-account valuations."""
from itertools import combinations

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import chart_attainable as a


def test_hull_keeps_endpoints_and_resolves_small_turns():
    points = {(1.,1.):1,(2.,2.):2,(3.,3.):3,(2.,2.+1.e-14):4}
    assert set(a.vertices(points).values())=={1,3,4}
    assert set(a.vertices({(1.,):1,(4.,):4,(2.,):2}).values())=={1,4}


@pytest.mark.parametrize("seed",range(5))
def test_exact_exhaustive_ledger(seed):
    rng = np.random.default_rng(seed)
    grid = np.arange(14)
    market = {sym:(rng.uniform(97,106,len(grid)),np.zeros(len(grid))) for sym in "ABCD"}
    items = []
    for k in range(8):
        s = "ABCD"[k%4]
        i = int(rng.integers(0,9))
        j = int(rng.integers(i+1,14))
        net = float(rng.uniform(-2.,4.))
        leg = dict(j=j,gross=net,net=net,fees=0.,friction=0.,funding=0.)
        items.append(dict(i=i,last=j,price=market[s][0][i],risk=2.,end_i=j,side=1,net_r=net,
                          event=str(k),model="M1-C",symbol=s,score=k,legs=[leg,leg]))
    bound = a.solve(items,[a.signed(t,market,grid) for t in items])
    terminal,peak = 0.,0.
    for count in range(len(items)+1):
        for subset in combinations(items,count):
            value = a.c.allocate(subset,market,grid,sample_at=slice(None))
            terminal = max(terminal,value["end"])
            peak = max(peak,float(value["sampled_equity"].max()))
    assert bound["end"]==pytest.approx(terminal,abs=1.e-8)
    assert bound["peak"]==pytest.approx(peak,abs=1.e-8)
    replay = a.c.allocate([items[i] for i in bound["witness"]],market,grid,sample_at=slice(None))
    assert replay["sampled_equity"][bound["stamp"]]==pytest.approx(peak,abs=1.e-8)


def test_asynchronous_spikes_cannot_be_added():
    items = [dict(i=0,last=3,symbol=s,score=10,event=s) for s in "AB"]
    result = a.solve(items,[np.array([0.,.5,0.,0.]),np.array([0.,0.,.5,0.])])
    assert result["peak"]==1500. and result["end"]==1000.


def test_second_entry_sees_first_fee_at_the_same_close():
    items = [dict(i=0,last=1,symbol=s,score=10,event=s) for s in "AB"]
    result = a.solve(items,[np.array([-.02,.1]),np.array([-.01,.2])])
    assert result["end"]==1296.
