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
