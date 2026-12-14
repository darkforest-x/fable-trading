"""Regression examples for post-sweep displacement evaluated at strict confirmation."""
import numpy as np
import pandas as pd
import pytest

from yoyo.research_workspace.m1d_cross_leg import H, bootstrap, displacements, first_cross, overlap


def test_space_right_box_uses_both_distinct_completed_hours():
    op = np.array([5414,5437,5362,5292,5288,5228])
    cl = np.array([5433,5368,5290,5285,5228,5186])
    i,flag = first_cross(np.arange(6)*H,op,cl,0,5,5238)
    assert flag=="cross" and i==4
    assert displacements(op,cl,i,5,100) == (.42,.60,1.02)


def test_first_post_sweep_cross_survives_rebound_and_future_candles():
    op = [12,11,9,14,8,30]
    cl = [8,9,13,6,7,1]
    ts = np.arange(6)*H
    i,_ = first_cross(ts,op,cl,0,4,10)
    assert i==1
    assert first_cross(ts[:5],op[:5],cl[:5],0,4,10)[0]==i
    assert displacements(op,cl,i,4,2)==(.5,1,2)
    assert first_cross(ts,op,cl,2,4,10)[0]==3


def test_equal_open_counts_but_close_or_wick_alone_cannot_cross():
    assert first_cross(np.arange(4)*H,[12,11,10,9],[12,10,9,8],0,3,10)[0]==2
    assert first_cross(np.arange(3)*H,[12,9,8],[11,9,7],0,2,10)==(None,"no_body_cross")
    assert first_cross(np.arange(2)*H,[12,9],[8,7],0,1,10)==(None,"sweep_below")
    vals = displacements([12,9],[8,7],None,1,1)
    assert vals[0]==2 and np.isnan(vals[1:]).all()


def test_gap_and_clock_boundaries_do_not_create_a_synthetic_move():
    assert first_cross(np.array([0,H,3*H]),[12,11,9],[11,8,7],0,2,10)==(None,"gap")
    with pytest.raises(ValueError):
        first_cross(np.arange(3)*H,[12,11,10],[11,8,7],0,2,10)
    with pytest.raises(ValueError):
        displacements([12,9],[8,7],1,1,1)


def test_paired_uncertainty_and_same_order_accounting():
    t=pd.DataFrame({"week_key":["a","b","b"],"net_r":[-1.,.2,1.2],"excess":[-2.,.3,.5],
                    "pair":["x","y","z"]})
    groups=overlap(t.iloc[:2],t.iloc[1:])
    assert {k:list(v.pair) for k,v in groups.items()}=={"added":["z"],"removed":["x"],"shared":["y"]}
    ci=bootstrap({"v0.4":t,"v0.5":t,"v0.6":t.assign(net_r=t.net_r+.5)},["a","b"],37,1000)
    assert ci["v0.5"]["delta_adjusted"]==[0.,0.]
    np.testing.assert_allclose(ci["v0.6"]["delta_adjusted"],[.5,.5])
    np.testing.assert_allclose(ci["v0.6"]["delta_per_week95"],[.5,1.])
