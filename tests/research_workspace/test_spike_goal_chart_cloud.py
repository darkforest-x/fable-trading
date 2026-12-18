from types import SimpleNamespace

import pytest

from yoyo.research_workspace.spike_goal import chart_cloud as m


def test_pivots_require_a_completed_hour_and_ignore_weekly_levels():
    h = [dict(t=0,end=m.k.H,h=11.,l=8.), dict(t=m.k.H,end=2*m.k.H,h=10.,l=7.)]
    r = dict(arm="V4.2",event="V4.2/ETH/0.0/3600.0/M3-A/1",t=2*m.k.H)
    box = m.levels(r,0,None,h)
    assert box["high"]==11 and box["low"]==7 and box["u1618"]==pytest.approx(13.472)
    with pytest.raises(AssertionError):
        m.levels(dict(r,t=r["t"]-1),0,None,h)
    with pytest.raises(AssertionError):
        m.levels(dict(r,arm="V3"),0,None,h)


def test_replay_truncates_each_timescale_with_new_york_offset():
    start = 5*m.k.H
    def rows(step):
        return [dict(end=i*step-start) for i in range(-10,120)]
    data = SimpleNamespace(series=[rows(step) for step in (4*m.k.H,m.k.H,m.o.QUARTER)])
    at = start+2*m.k.H+m.o.QUARTER
    recs = m.clipped(data,start,at)
    assert [r[-1]["end"] for r in recs]==[-m.k.H,2*m.k.H,2*m.k.H+m.o.QUARTER]


def test_overlap_preserves_events_but_excludes_post_cutoff_retest_volume():
    t = m.x.u.SPLIT
    before = dict(event="a",t=t-1,stages=[dict(t=t-1)],volume=dict(impulse=1.6))
    after = dict(before,stages=before["stages"]+[dict(t=t)],volume=dict(impulse=1.6,retest=.8))
    batches = [dict(period="primary",watches=[before]),dict(period="recent",watches=[after])]
    assert m.overlap(batches)==1
    after["volume"]["impulse"] = 1.7
    with pytest.raises(AssertionError):
        m.overlap(batches)
