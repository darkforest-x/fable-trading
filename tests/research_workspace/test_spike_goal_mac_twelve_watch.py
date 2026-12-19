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


def test_noon_signal_cannot_read_its_own_new_watch_or_yesterdays_stale_one():
    from yoyo.research_workspace.spike_goal import mac_twelve_watch_capital as cap
    grid = [m.o.FIVE*i for i in range(5*144)]
    def ticket(i):
        return dict(event=f"Weekly/V3/A/{i}",symbol="A",side=1,draw=0,i=i+1,time=grid[i+1],model="M2-A")
    s = m.STEP
    v = dict(t=3*s,watch="V4.2",ready=s,broken=2*s,key="x",origin=2*s,lower=1,low=2,mid=3,high=4)
    view = cap.calendar({"A":[v]})
    orders = [ticket(i) for i in (431,432,433,575,576)]
    assert list(cap.qualify(orders,view,grid))==["Weekly/V3/A/433","Weekly/V3/A/575"]
    assert cap.qualify([ticket(576)],cap.calendar({"A":[v,dict(v,t=4*s)]}),grid)
