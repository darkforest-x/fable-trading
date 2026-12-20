import shutil

import pytest

from yoyo.research_workspace.spike_goal import mac_v6_protected_room as study

COIN = "BTC-USDT-SWAP"


def test_equal_targets_use_two_maker_exits_and_strict_zero_is_rejected():
    row = study.quoted(COIN, 1, 4999., 5005., 5005.)
    assert row["message"]["same"] and row["net"] == 0 and not row["keep"]
    assert study.quoted(COIN, 1, 4999., 5005.01, 5005.01)["keep"]


def test_split_runner_is_charged_taker_and_slippage_in_both_directions():
    for side in (1, -1):
        row = study.quoted(COIN, side, 100, 100+side*.17, 100+side*.8)
        assert row["first_net"] > 0 > row["other_net"] and not row["keep"]
        wider = study.quoted(COIN, side, 100, 100+side*.4, None)
        assert wider["keep"] and wider["other_net"] == row["other_net"]
        assert study.quoted(COIN, side, 100, 100+side*.17, 100+side*.17)["keep"]
    with pytest.raises(ValueError):
        study.quoted(COIN, -1, 100, 99, 99.2)


def test_protection_uses_native_research_tick_for_small_prices():
    v = study.quoted("PEPE-USDT-SWAP", 1, .00000446, .0000046, .0000048)
    assert v["message"]["protection"] == "0.0000044645" and v["keep"]


@pytest.mark.skipif(not shutil.which("swiftc"), reason="Requires offline Swift observer")
def test_swift_quotes_are_independent_of_realized_legs_and_future_prices(tmp_path):
    exe = study.build(tmp_path)
    order = dict(i=0, symbol=COIN, price=4999., time=100, side=1, score=1, model="M1", targets=[5005., 5005.])
    items = [dict(order, event="a", legs=None), dict(order, event="b", targets=[5060., None])]
    a = study.screen(items, {COIN: ([4999., 2.],)}, [100, 200], exe)
    b = study.screen(items[::-1], {COIN: ([4999.],)}, [100], exe)
    assert a == b and not a["a"]["keep"] and a["b"]["keep"]
