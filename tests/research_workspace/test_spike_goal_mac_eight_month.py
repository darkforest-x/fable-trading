import pytest

from yoyo.research_workspace.spike_goal import mac_eight_month as chart


def test_pairs_use_utc_open_and_exact_hourly_children():
    h = chart.old.H
    hours = [(i*h,10+i,12+i,9+i,11+i,1.) for i in range(8)]
    pair = [(0,10,15,9,14,4.),(4*h,14,19,13,18,4.)]
    assert chart.aggregate(pair,hours)==[(0,10,19,9,18,8.)]
    with pytest.raises(AssertionError):
        chart.aggregate(pair[:1],hours)
    with pytest.raises(AssertionError):
        chart.aggregate([pair[0],(5*h,*pair[1][1:])],hours)
    with pytest.raises(AssertionError):
        chart.aggregate(pair,hours[:4]+hours[3:7])
    with pytest.raises(AssertionError):
        chart.aggregate(pair[:-1]+[(4*h,14,20,13,18,4.)],hours)


def test_prefix_preserves_exactly_two_constituents():
    def rows(n,step):
        return [dict(time=i*step) for i in range(n)]
    full = dict(book=dict(A=dict(bars=rows(2,28800),four=rows(4,14400),anchor={})),btc=rows(16,3600))
    x = chart.clipped(full,28800)
    assert len(x["btc"])==8 and len(x["book"]["A"]["four"])==2
    assert x["book"]["A"]["bars"]==[dict(time=0)]
    assert "CandleAggregator.aggregate(a.four, into: .h8)" in chart.source()
    assert len(full["book"]["A"]["bars"])==2
    with pytest.raises(AssertionError):
        chart.clipped(full,43200)


def test_h8_ready_and_cut_do_not_shift_by_dst():
    for w,until in chart.months(chart.chain.WINDOWS):
        assert until%chart.STEP==0 and w["ready_ms"]<until
        assert until<chart.old.month.month_window(w["expires_ms"])["ready_ms"]
