import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_sign_routing as m


def test_perfect_order_still_misses_large_later_winner_and_peak_is_not_banked():
    items = [dict(event=k,i=i,last=z,symbol=k,score=1,end_i=end)
             for k,i,z,end in [("A",0,3,3),("B",0,3,3),("C",1,3,3),("D",3,4,4)]]
    values = [[0.,.03,0.,.01],[0.,0.,0.,.01],[0.,0.,.3],[0.,.05]]
    paths = {t["event"]:(np.array(v),np.full(len(v)-1,.5)) for t,v in zip(items,values)}
    whole = m.route(items,paths)
    curve = m.deferrals(items,paths,whole)
    assert curve["blocks"]==2 and curve["minimum"] is None
    assert whole["end"]==pytest.approx(1020*1.05)
    assert curve["maxima"][0]==pytest.approx(whole["end"])
    assert curve["maxima"][1]>=1000*1.30*1.05


def test_sign_is_after_cost_and_local_to_each_clock():
    rows = [dict(event="same",draw=i,net_r=v) for i,v in enumerate([-.001,0.,.001])]
    assert m.future.positive(rows)==[rows[2]]
