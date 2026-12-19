import pytest

from yoyo.research_workspace.spike_goal import mac_twelve_watch as m


def test_h12_cuts_and_native_probe():
    def bars(step):
        return [dict(time=t) for t in range(0,86400,step)]
    data = dict(first=43200,end=86400,days=bars(43200),four=bars(14400),btc=bars(3600))
    clipped = m.clip(data,43200)
    assert [len(clipped[k]) for k in ("days","four","btc")]==[1,3,12]
    assert ".d1" not in m.source() and m.source().count(".h12")==8
    with pytest.raises(AssertionError):
        m.clip(data,43201)


def test_partial_or_disagreeing_twelve_hour_candle_is_never_backfilled():
    t = m.daily.START
    h = [(t+i*m.radar.HOUR,1,2,.5,1.5) for i in range(12)]
    assert m.audit([h[0]],h)==[]
    with pytest.raises(AssertionError):
        m.audit([h[0]],h[:-1])
    with pytest.raises(ValueError):
        m.audit([(t,1,2.01,.5,1.5)],h)
