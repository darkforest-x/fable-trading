import numpy as np

from yoyo.research_workspace.spike_goal import recovered as x

H = 3600


def candles():
    # Closed lows and closes in the third and fourth OHLC columns.
    return np.array([[i*H, 11, 12, lo, cl] for i,(lo,cl) in
                     enumerate([(10,11),(9,9.5),(8,9.5),(9,10),(7,9)])])


def test_gate_handles_strict_lower_contact_and_reclaim_order():
    h = candles()
    levels = [dict(ready=H,line=9,low=10,end=2*H)]
    assert x.gate(h,levels,2*H*1000)["state"] == "no_sweep"
    assert x.gate(h,levels,3*H*1000)["state"] == "no_recovery"
    recovered = x.gate(h,levels,4*H*1000)
    assert recovered["state"] == "recovered"
    assert (recovered["sweep"],recovered["reclaim"]) == (3*H,4*H)
    assert x.gate(h[:4],levels,4*H*1000) == recovered


def test_later_box_cannot_erase_an_earlier_decision():
    levels = [dict(ready=H,line=9,low=10),dict(ready=5*H,line=8,low=9)]
    assert x.gate(candles(),levels,4*H*1000)["state"] == "recovered"
    assert x.gate(candles(),levels,5*H*1000)["state"] == "no_sweep"
    assert x.gate(candles(),levels[1:],4*H*1000)["state"] == "unavailable"
