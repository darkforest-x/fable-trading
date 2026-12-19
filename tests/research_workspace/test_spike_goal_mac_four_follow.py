from types import SimpleNamespace

import pytest
from yoyo.research_workspace.spike_goal import mac_four_follow as f


def test_origin_from_complete_4h_not_first_quarter(monkeypatch):
    step = f.STEP
    at = 7*step
    row = dict(t=at,arm="V3",origin=3*step,model="M3-A",msb=at,side=1,skip="no_plan",
               recovery=False,close=15,event="e",symbol="ETH-USDT-SWAP",score=68)
    levels = dict(low=8,high=14)
    last = dict(c=15)
    def closed(*_):
        return [dict(t=3*step,l=6),last],[dict(t=3*step,l=7),last],[dict(t=3*step,l=8),last]
    monkeypatch.setattr(f.cloud,"clipped",closed)
    box,e = f.context(row,0,SimpleNamespace(levels=levels))
    assert box==levels and e["origin"]==6 and e["msb"]==14
    for change in (dict(t=6*step),dict(origin=7*step),dict(arm="V4.2"),dict(close=14)):
        with pytest.raises(AssertionError):
            f.context(dict(row,**change),0,SimpleNamespace(levels=levels))
