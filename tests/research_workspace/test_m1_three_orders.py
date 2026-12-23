"""Integration checks across observation, ordering and skip handling."""

from yoyo.research_workspace.spike_goal import m1_three_clocks as joint


def test_expired_room_at_last_confirmation_keeps_signal_but_never_an_early_fill():
    u = joint.QUARTER
    q = {
        "clock": "15m",
        "symbol": "ETH",
        "model": "M1-A",
        "side": 1,
        "week": "week",
        "period": "primary",
        "edge_ms": u,
        "origin": 9 * u,
        "msb": 10 * u,
        "first_retest_ms": 10 * u,
        "plan_time": 10 * u,
        "t": 11 * u,
        "mon_low": 100,
        "sweep_price": 96,
        "first_retest_price": 99,
        "stop": 95.856,
        "mid": 110,
        "target": 120,
        "expires": 60 * u,
        "close": 101,
        "score": 83,
        "event": "q",
        "other_event": "h",
        "missed": False,
    }
    f = dict(q, clock="5m", event="f", origin=9 * u + 300000)
    h = dict(
        q,
        clock="1h",
        event="h",
        other_event="q",
        origin=8 * u,
        t=16 * u,
        plan_time=15 * u,
        close=111,
        skip="insufficient_room",
    )
    assert not joint.assemble([q], [h], {}, 0.002)[0]
    assert not joint.assemble(
        [dict(q, missed=True, other_event="")], [], {"q": f}, 0.002
    )[0]
    [result], _ = joint.assemble([q], [h], {"q": f}, 0.002)
    assert result["last"] == ["1h"] and result["wait_from_15m"] == 75
    assert result["order"] is h
    assert joint.detail(result)["模拟成交价"] == ""
    summary = joint.summarize([h], "M1-A", "all", "primary")
    assert (summary["信号"], summary["成交"], summary["胜率"]) == (1, 0, "")
