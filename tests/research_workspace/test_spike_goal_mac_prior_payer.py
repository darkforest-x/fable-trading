"""Payer-side admission is not the complement when a tick is absent or zero."""
import pytest

from yoyo.research_workspace.spike_goal import mac_prior_payer as m


def test_both_sides_and_no_rate(tmp_path):
    rows = [dict(signal=7,settlement=0 if r is None else 2,rate=r,side=s,
                 keep=r is not None and s*r<0) for s in (1,-1) for r in (-.001,0,.001,None)]
    decisions = [m.project(r)["keep"] for r in rows]
    assert decisions==[False,False,True,False,True,False,False,False]
    assert m.source.day.pool.native.invoke(m.build(tmp_path),rows)==decisions


def test_current_settlement_or_corrupt_previous_label_rejected(tmp_path):
    q = dict(signal=5,settlement=5,rate=.002,side=1,keep=False)
    assert m.source.day.pool.native.invoke(m.build(tmp_path),[q])==[False]
    with pytest.raises(AssertionError):
        m.project(q)
    with pytest.raises(AssertionError):
        m.project(dict(q,settlement=1,keep=True))
