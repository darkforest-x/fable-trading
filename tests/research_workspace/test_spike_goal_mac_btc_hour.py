import pytest

from yoyo.research_workspace.spike_goal import mac_btc_hour as b


def test_benchmark_also_the_only_target():
    text = b.source()
    assert 'where sym == "BTC-USDT-SWAP"' in text
    assert 'let reference = msg.book["BTC-USDT-SWAP"]!' in text
    assert text.count("if let low = a.low, let high = a.high")==1
    assert text.index("precondition(cut > msg.start + 86400)")<text.index('record("V3",')
    assert 'advanceRetests("V3"' in text and "advanceRetests(arm," in text


def test_structural_only_monday_and_first_weekly_close():
    h,d = b.radar.HOUR,b.p.DAY
    w = dict(start=0,cutoff=7*d)
    assert b.clocks(dict(w,monday=True),d)=={"V4.2":24,"V4.2-both":24}
    assert b.clocks(w,d+h)=={"V3":1,"V4.2":1,"V4.2-both":1}
    with pytest.raises(AssertionError):
        b.clocks(w,d)
    with pytest.raises(AssertionError):
        b.clocks(dict(w,monday=True),d+h)
