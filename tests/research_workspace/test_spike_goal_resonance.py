import numpy as np

from yoyo.research_workspace.spike_goal import resonance as r


def prices(n):
    return np.column_stack([np.arange(n)*3600, np.full((n, 4), [10., 11., 8., 9.])])


def test_cannot_use_unclosed_bars_or_later_boxes():
    h = prices(4)
    h[1,3:5] = [7, 10]
    boxes = [dict(ready=0, line=8, low=10, recovery="future"),
             dict(ready=10800, line=7, low=9)]
    assert r.decide(h, boxes, 7199)["state"] == "no_sweep"
    g = r.decide(h, boxes, 7200)
    assert g["sweep"] == g["reclaim"] == 7200
    assert g["state"] == "recovered" and "recovery" not in g
    assert r.decide(h,boxes,10800)["state"] == "no_sweep"
    assert r.decide(h,boxes[1:],9000)["state"] == "unavailable"


def test_registered_recovery_deadline_and_first_sweep():
    h = prices(26)
    h[0,3] = h[23,3] = 7.
    boxes = [dict(ready=0,line=8.,low=10.)]
    h[25,4] = 10.
    assert r.decide(h, boxes, 26*3600)["state"] == "no_recovery"
    h[24,4] = 10.
    assert r.decide(h, boxes, 26*3600)["reclaim"] == 25*3600


def test_breakeven_only_after_first_target():
    prices = np.array([8,9,10,11,12,9])
    assert r.touch.sequence(prices,10,12,9) == (2,4,False)
    prices[3] = 9
    assert r.touch.sequence(prices,10,12,9) == (2,4,True)
    assert r.touch.sequence(prices,11,12,9) == (4,4,False)
