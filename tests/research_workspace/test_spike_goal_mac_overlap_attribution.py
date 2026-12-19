from math import exp,prod

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_overlap_attribution as m


def test_segment_prices_are_original_marks_and_do_not_reset_capital():
    curve = np.array([1000,990,1250,1200,1500,1350],float)
    times = np.arange(6)*5
    r = m.segments(times,curve,[0,10,20,25])
    assert r["growth"]==pytest.approx([1.25,1.2,.9])
    with pytest.raises(AssertionError):
        m.segments(times,curve,[0,11,25])


def test_common_growth_cancels_in_relative_window_bridge():
    def make(q):
        return dict(times=list(range(5)),growth=q)
    data = {k:dict(base=make([1]*4),extra=make(v)) for k,v in
            (("primary",[1.2,1.5,.7,2]),("recent",[1.5,.7,2,.8]))}
    r = m.bridge(data)
    assert r["factors"]==pytest.approx([1/1.2,1,1,1,.8])
    assert exp(sum(r["log_points"])/100)==pytest.approx(r["recent"]/r["primary"])


def test_right_edge_is_excluded_and_expiry_is_separate_from_decision():
    row = dict(signal=2,terms=1,funding=2,reserve=True,funded=True,expiry=4,last=4,net_r=.1)
    a,b = dict(a=row,b=dict(row,signal=1)),dict(a=dict(row,expiry=6),c=dict(row,signal=4))
    check = m.reconcile(a,b,2,4)
    assert check["primary"]==check["recent"]==check["common"]==1
    assert [k for k,v in check["changes"].items() if v]==["expiry"]
    assert not check["left_only"] and not check["right_only"]
