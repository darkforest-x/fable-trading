import pytest

from yoyo.research_workspace.spike_goal import mac_two_hour as study


def candles(start,n,step):
    return [dict(time=start+i*step,high=10,low=5,open=6,close=7,volume=step/900,
                 confirmed=True) for i in range(n)]


def test_partial_first_and_last_bucket_drop_without_shifting():
    a = dict(h=candles(3600,6,3600),q=candles(3600,24,900))
    assert study.validate(a,7*3600000)==2
    assert [v["time"] for v in a["bars"]]==[7200,14400]
    assert a["bars"][-1]["volume"]==8
    a["h"][-1]["high"] = 1e7
    assert study.validate(a,7*3600000)==2 and a["bars"][-1]["high"]==10


def test_clock_gap_and_different_ohlc_fail_closed():
    with pytest.raises(AssertionError):
        study.aggregate(candles(0,2,3600)+candles(10800,2,3600),3600)
    a = dict(h=candles(0,2,3600),q=candles(0,8,900))
    a["q"][2]["high"] += 1
    with pytest.raises(AssertionError):
        study.validate(a,7200000)


def test_existing_auxiliary_clocks_unchanged():
    text = study.source()
    assert "nativeH4Candles: closed(a.f, 14400, at)" in text
    assert "rangePeriod: .h2" in text and "chartPeriod: .h2" in text
    assert "let btc = closed(reference.h, 3600, at)" in text
    assert text.count("m15Candles: q")==2
