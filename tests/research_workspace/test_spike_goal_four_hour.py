"""Check UTC alignment, native auxiliary scope and existing admission freshness."""
from yoyo.research_workspace.spike_goal import four_hour as h


def test_ny_mondays_and_dst_do_not_shift_the_four_hour_grid():
    hour = h.radar.HOUR
    for offset in (4,5):
        b = dict(start=offset*hour,expires=(offset+168)*hour,cutoff=(offset+168)*hour-h.o.QUARTER)
        m = dict(b,monday=True,cutoff=b["start"]+h.p.DAY)
        clocks = [*h.window(m,m["cutoff"]),*h.window(b,b["cutoff"])]
        assert clocks==list(range(8*hour,b["expires"],4*hour))
        assert len(h.window(m,m["start"]+hour))==0


def test_native_four_hour_never_uses_future_quarters_or_an_expanded_freshness_rule():
    source = h.source()
    assert "closed(a.q, 900, at)" in source and "closed(a.f, step, at)" in source
    assert "evalPeriod: .h4" in source and "rangePeriod: .h4" in source
    assert "if !isMonday" in source and source.count("m15Candles: q")==2
    t = 8*h.radar.HOUR
    row = dict(t=t,model="M1-C",plan_time=t-5*h.o.QUARTER,score=70)
    assert h.radar.reason(row,0.0)=="stale_retest"


def test_extended_november_week_never_uses_an_earlier_fill(monkeypatch):
    from yoyo.research_workspace.spike_goal import four_hour_capital as a
    records = [dict(event=k,draw=0,time=a.u.START+h.o.FIVE) for k in ("shared","longer")]
    feed = dict(validation=dict(extended=["longer"]),batches=[
        dict(period="recent",rows=[dict(event=k,levels=[1,2,3]) for k in ("shared","longer","new")])])
    def check(prior,rolling,first,common,*,rates):
        assert first==dict(shared=records[0])
        assert [t["event"] for t in common]==["shared","new"]
        assert rates=={"rate":1}
        return "ok"
    monkeypatch.setattr(a.uc,"reuse_shared",check)
    assert a.rolling_reuse(dict(tickets=records),feed,{},dict(rate=1))==("ok",{"shared"})
