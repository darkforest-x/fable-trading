"""Causality and paired-resampling checks for first-strict-body screening."""
import numpy as np
import pandas as pd
import pytest

from yoyo.research_workspace.m1d_displacement import ARMS, H, feature_at_close, joint_intervals, thresholds


def fake_atr(ts,h,l,c,step,length):
    assert step == H and length == 14
    return pd.Series(h-l).rolling(length).mean().to_numpy()


def test_prior_atr_excludes_whole_confirmation_bar_and_the_future():
    prices = np.tile([[100,103,99,100]], (20,1)).T
    prices[:,14] = [100,200,96,98]
    ts = np.arange(20)*H
    body, atr, ratio = feature_at_close(ts, prices, np.array([15*H]), fake_atr)
    assert (body.item(),atr.item(),ratio.item()) == (2,4,.5)
    prices[:,15:] *= 1000
    assert feature_at_close(ts, prices, np.array([15*H]), fake_atr)[2].item() == .5


def test_feature_rejects_missing_hours_and_has_no_seed_fallback():
    ts = np.arange(20)*H
    ts[15:] += H
    px = np.tile([[101,103,99,100]], (20,1)).T
    assert np.isnan(feature_at_close(ts, px, np.array([H,14*H,17*H]), fake_atr)[2]).all()
    with pytest.raises(ValueError, match="Missing confirmation"):
        feature_at_close(ts, px, np.array([16*H]), fake_atr)


def test_exact_floor_bearish_only_and_missing_values():
    scores = pd.Series([np.nan,-2,0,.1,.25,.50,.75,1,1.50])
    masks = thresholds(scores,lambda x,cuts: pd.DataFrame({v:x>=v for v in cuts}))
    assert list(masks.columns) == ARMS
    assert masks.sum().tolist() == [9,6,5,4,3,2,1]
    assert masks["ge_0.50"].iloc[5] and not masks.bearish.iloc[2]


def test_shared_week_weights_preserve_equal_arms_and_include_zero_weeks():
    f = pd.DataFrame({"week_key":["a","a","b"],"net_r":[1.,-2.,.5],"excess":[2.,1.,.7]})
    for name in ARMS:
        f[name] = True
    f[ARMS[-1]] = [True,True,False]
    ci = joint_intervals(f,["a","b","c"],20261214,draws=1000)
    assert ci["bearish"]["delta_adjusted"] == [0.,0.]
    assert ci["bearish"]["delta_week95"] == [0.,0.]
    assert 0 < ci[ARMS[-1]]["valid"] < ci["all"]["valid"] < 1000
    assert ci[ARMS[-1]]["mean95"] == [-.5,-.5]
