import pytest
from yoyo.research_workspace.spike_goal import chart_demand as q


def test_query_both_native_routes():
    source = q.d.instrument(q.source())
    assert "let interval = 900.0" in source and "if !isMonday {" in source
    assert "for sym in msg.book.keys.sorted() {" in source
    assert "let via = floor(at / 3600) * 3600" in source


def test_require_common_packet_and_nonoverlapping_symbols():
    def packet(symbol,digest="one"):
        return dict(symbols=[q.b.BTC,q.b.ETH],first={},windows={},minimum_stop=0.01,
                    batches=[dict(feed_sha=digest,rows=[dict(symbol=symbol)])])
    assert len(q.merge(packet(q.b.ETH),packet(q.b.BTC))["batches"][0]["rows"])==2
    with pytest.raises(AssertionError):
        q.merge(packet(q.b.ETH),packet(q.b.BTC,"two"))
    with pytest.raises(AssertionError):
        q.merge(packet(q.b.ETH),packet(q.b.ETH))


def test_baselines_keep_each_account_separate_from_union():
    from yoyo.research_workspace.spike_goal import chart_demand_capital as a
    groups = {k:{arm:dict(account=(arm,k)) for arm in a.chart.ARMS} for k in ("all","matched","random1","random2")}
    groups["all"]["union"] = dict(ceiling=1)
    reference = a.align(groups)
    assert set(reference)==set(a.chart.ARMS)
    assert reference["V4.2-both"]["random1"]==("V4.2-both","random1")
