import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_volume_share as v


def test_rank_by_share_includes_last_closed_bar_and_excludes_future(tmp_path):
    peers = ["A","B","C","D"]
    series = {s:np.ones(289)*m for m,s in enumerate(peers,1)}
    series["A"][287] = 4.
    series["C"][288] = 1.e6
    pairs = [v.observe(s,peers,series,287) for s in peers]
    assert [r["rank"] for _,r in pairs]==[1,2,3,4]
    assert all(r["leaders"]==["A","B"] for _,r in pairs)
    assert pairs[0][1]["hour"]==15. and pairs[0][1]["day"]==291.
    assert v.pool.native.invoke(v.build(tmp_path),[q for q,_ in pairs])==[True,True,False,False]
    series["C"][288] = np.nan
    assert pairs==[v.observe(s,peers,series,287) for s in peers]


def test_missing_or_zero_daily_volume_never_becomes_a_rank():
    peers = ["A","B"]
    for bad in (np.zeros(288),np.full(288,np.nan),np.full(288,-1.)):
        with pytest.raises(AssertionError):
            v.observe("A",peers,{"A":np.ones(288),"B":bad},287)
