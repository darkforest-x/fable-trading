import pytest

from yoyo.research_workspace.spike_goal import local_plus_four_vvv as stress


def test_remove_symbol_not_direction_profit_or_event_substring():
    a = dict(event="V3/a",symbol="VVV-USDT-SWAP",draw=0,net_r=-1)
    b = dict(event="V4.2-both/VVV",symbol="ETH-USDT-SWAP",draw=0,net_r=5)
    assert stress.retained([a,b,dict(a,draw=1,net_r=2),dict(b,draw=1,net_r=-4)])=={b["event"]}
    assert stress.retained([b])=={b["event"]}


def test_control_symbol_drift_fails_before_admission():
    t = dict(event="V3/a",symbol="VVV-USDT-SWAP",draw=0)
    with pytest.raises(AssertionError):
        stress.retained([t,dict(t,symbol="ETH-USDT-SWAP",draw=2)])
