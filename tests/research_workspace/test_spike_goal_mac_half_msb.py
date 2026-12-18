import pytest

from yoyo.research_workspace.spike_goal import mac_half_msb as m


def test_observations_are_taken_from_the_full_native_radar_before_trade_filtering():
    source = m.source()
    assert source.index("watches.append")>source.rindex("ranges: ranges")
    assert 'r.stage == .msbConfirmed || r.stage == .active' in source
    assert 'r.factorTags.contains("-1.618")' in source
    assert "entry_time" not in m.WATCH


def test_first_visible_observation_may_lag_msb_but_cannot_postdate_the_active_sweep():
    step = m.mac.half.STEP
    row = dict(arm="V4.2",model="M1-C",swept=True,event="a",origin=step,t=4*step,symbol="ETH")
    full = dict(half_sha="x",history_checks=8,history_diffs=0,decisions=4,rows=[row])
    old = dict(full,cutoff=5*step,rows=[dict(row,skip="insufficient_room")])
    item = dict(row,t=3*step,msb=2*step,ready=step,rank=2)
    m.verify(dict(full,watches=[item]),old)
    for change in (dict(t=5*step),dict(msb=4*step),dict(t=3*step+1)):
        with pytest.raises(AssertionError):
            m.verify(dict(full,watches=[dict(item,**change)]),old)
