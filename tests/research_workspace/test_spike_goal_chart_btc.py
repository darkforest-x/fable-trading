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


def test_exact_btc_units_round_trip_and_off_grid_rejection():
    import pandas as pd
    from yoyo.research_workspace.spike_goal import radar_capital as cap
    scale = 10**7
    price = 90750.1
    assert abs(price/1e-7-round(price/1e-7))>1e-5
    leg = dict(entry=price,side=1,stop=89000.1111111,target_price=92000.3333333)
    leg["risk"] = leg["entry"]-leg["stop"]
    frame = pd.DataFrame(dict(close=[price]))
    quotes,(item,) = cap.integer_book(frame,[leg],scale)
    assert quotes.iloc[0,0]/scale==price
    row = dict(item,quantity=1,exit_price=item["target_price"],protection=item["stop"],
               be_price=item["entry"],framework_commission=50*scale,
               gross_r=(item["target_price"]-item["entry"])/item["risk"])
    restored = cap.restore_quotes(pd.DataFrame([row]),scale).iloc[0]
    assert all(restored[k]==v for k,v in leg.items()) and restored.exit_price==leg["target_price"]
    for bad in (dict(leg,stop=89000.11111111), dict(leg,risk=5.)):
        with pytest.raises(AssertionError):
            cap.integer_book(frame,[bad],scale)
    with pytest.raises(AssertionError):
        cap.integer_book(frame+1e-8,[leg],scale)
