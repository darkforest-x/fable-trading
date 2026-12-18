"""Test the immutable control and the BTC-only incremental chart scope."""
import pytest

from yoyo.research_workspace.spike_goal import chart_btc as b


def test_only_original_btc_and_eth_all_quarters():
    body = b.source()
    assert 'where sym == "BTC-USDT-SWAP" || sym == "ETH-USDT-SWAP"' in body
    assert 'let reference = msg.book["BTC-USDT-SWAP"]!' in body
    assert "if !isMonday {" in body and "let interval = 900.0" in body
    assert "nowCloseTime" not in body
    with pytest.raises(AssertionError):
        b.both(body)


def test_full_eth_parity_includes_score_and_ignores_future_execution():
    eth = dict(symbol=b.ETH,t=100,model="M1-C",score=71)
    prior = [dict(eth,levels=[1,2,3],entry_time=101),dict(eth,t=102)]
    btc = dict(eth,symbol=b.BTC)
    assert b.validate([btc,eth],prior,100)==1
    for changed in ([dict(eth,score=70)],[],[eth,dict(btc,t=101)],[eth,dict(btc,model="M4-B")]):
        with pytest.raises(AssertionError):
            b.validate(changed,prior,100)


def test_benchmark_admission_is_explicit_and_unique():
    from yoyo.research_workspace.spike_goal import radar_capital as cap
    data = dict(symbols=[b.BTC,b.ETH],increment=[b.BTC])
    assert cap.tradable_symbols(data)==[b.ETH]
    assert cap.tradable_symbols(data,data["increment"])==[b.BTC]
    for bad in ([b.BTC,b.BTC],["unknown"]):
        with pytest.raises(AssertionError):
            cap.tradable_symbols(data,bad)


def test_funding_cannot_replace_an_existing_instrument(monkeypatch):
    from yoyo.research_workspace.spike_goal import chart_btc_capital as v
    data = dict(increment=[b.BTC],symbols=[b.BTC,b.ETH],funding=dict(earlier="a",rolling="z"))
    newer = dict(hashes={b.ETH:"unchanged"},funding={})
    old = {}
    monkeypatch.setattr(v.c,"bars",lambda *args:(None,"btc"))
    v.attach(data,old,newer)
    assert old=={b.BTC:"a"} and newer==dict(hashes={b.BTC:"btc",b.ETH:"unchanged"},funding={b.BTC:"z"})
    with pytest.raises(AssertionError):
        v.attach(data,old,newer)
