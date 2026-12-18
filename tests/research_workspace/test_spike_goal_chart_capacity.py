"""Compare peak certificates to exhaustive small portfolios and older terminal bounds."""
from itertools import combinations

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import chart_capacity as m


def parent(sym,n,i,j,net,entry=100.):
    leg = dict(j=j,gross=net,net=net,fees=0.,friction=0.,funding=0.)
    return dict(symbol=sym,event=str(n),i=i,last=j,end_i=j,risk=2.,price=entry,side=1,score=60,
                model="M1-C",net_r=net,legs=[leg,leg])


def test_every_intervening_mark_and_overlapping_slots():
    grid = np.arange(11)
    market = {s:(np.array([100.,100.,108.,100.,117.,103.,100.,100.,135.,100.,100.]),np.zeros(11))
              for s in "ABC"}
    rows = [parent("A",1,0,4,2.),parent("B",2,0,5,-1.),parent("A",3,1,5,4.),
            parent("C",4,1,5,2.),parent("B",5,2,6,3.,108.),parent("A",6,2,6,3.,108.),
            parent("A",7,4,7,1.,117.),parent("C",8,5,9,-2.,103.)]
    paths = {t["event"]:m.fractions(t,market,grid) for t in rows}
    cap = m.compute(rows,paths)
    assert cap["end"]==pytest.approx(m.oc.ceiling(rows,market,grid)["upper"])
    assert cap["peak"]>cap["end"]
    for n in range(len(rows)+1):
        for subset in combinations(rows,n):
            account = m.c.allocate(subset,market,grid,sample_at=slice(None))
            assert account["end"]<=cap["end"] and account["sampled_equity"].max()<=cap["peak"]


def test_final_intraperiod_spike_and_profitable_weeks():
    rows = [parent("A",n,2*n,2*n+2,0.) for n in range(4)]
    paths = {str(n):np.array([0.,0.,3.]) for n in range(4)}
    paths["3"] = np.array([0.,1.,0.])
    cap = m.compute(rows,paths)
    assert cap["end"]==64000. and cap["peak"]==128000.
    assert m.weeks(rows,paths,np.arange(9),cap)["minimum_profitable_prior_weeks"]==3
    rows[-1]["i"] -= 1
    with pytest.raises(AssertionError):
        m.weeks(rows,paths,np.arange(9),cap)
