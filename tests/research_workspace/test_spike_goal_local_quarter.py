import pytest
from yoyo.research_workspace.spike_goal import local_quarter as q


def test_count_distinguishes_monday_from_later_clocks():
    b = dict(start=0,missing=["new"])
    assert q.count(dict(b,monday=True),q.p.DAY,26)==96*25
    assert q.count(b,q.p.DAY+2*q.o.QUARTER,26)==50
    with pytest.raises(AssertionError):
        q.count(b,q.p.DAY+q.o.FIVE,26)


def test_require_the_benchmark_in_both_feeds():
    btc,eth = q.bc.b.BTC,q.bc.b.ETH
    def packet(symbol):
        return dict(symbols=[btc,eth],first={},windows={},minimum_stop=0.01,
                    batches=[dict(start=0,period="recent",cutoff=q.p.DAY,missing=[],decisions=96,
                                  monday=True,feed_sha="a",rows=[dict(symbol=symbol)])])
    assert q.combined(packet(eth),packet(btc))["batches"][0]["decisions"]==192
    bad = packet(eth)
    bad["batches"][0]["decisions"] = 192
    with pytest.raises(AssertionError):
        q.combined(bad,packet(btc))
