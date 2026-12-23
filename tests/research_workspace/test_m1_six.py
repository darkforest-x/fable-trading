"""Causality and alignment checks for the six-state M1 attribution."""

import numpy as np

from yoyo.research_workspace.spike_goal import m1_six_inputs as si


def daily(prices):
    return [
        [str(si.LEFT + i * si.DAY), p, p + 1, p - 1, p, 0, 0, 0, "1"]
        for i, p in enumerate(prices)
    ]


def test_only_prior_completed_closes():
    rows = daily(np.arange(100, 400, dtype=float))
    day = si.LEFT + 260 * si.DAY
    start = si.labels(rows)
    assert start[day] == "strong_up"
    assert start[si.LEFT + 210 * si.DAY] == "unknown"
    rows[260][4] = 101
    changed = si.labels(rows)
    assert changed[day] == start[day]
    assert changed[day + si.DAY] == "pullback"


def test_six_states_and_calendar():
    t = si.LEFT + 260 * si.DAY
    prices = np.arange(500, 200, -1, dtype=float)
    assert si.labels(daily(prices))[t] == "strong_down"
    prices[259] = 450
    assert si.labels(daily(prices))[t] == "bounce"
    prices[:] = 245
    assert si.labels(daily(prices))[t] == "high_range"
    prices[259] = 240
    assert si.labels(daily(prices))[t] == "low_range"
    assert len(set(si.PHASES)) == 6


def test_locked_gates_and_exits():
    q = si.config()
    assert q["entries"] == {
        "A": "rejected_h4",
        "B": "rejected_h4",
        "C": "edge_top",
        "D": "top",
    }
    assert list(q["plan"].values()) == [[0.1, "stop", 1.0]] * 4
    for code, gate in q["entries"].items():
        k = si.b.RULES.index(gate)
        for each in range(128):
            vals = [bool(each & (1 << j)) for j in range(7)]
            room, edge, top, h4 = vals[:4]
            bits = [room, edge, False, False, top, False, False, h4, False, False]
            expected = (
                edge and h4
                if code in "AB"
                else room and edge and top
                if code == "C"
                else top
            )
            assert bool(si.b.gates(*np.asarray(bits), k)) == expected


def test_late_print_and_weighted_cashflow():
    from yoyo.research_workspace.spike_goal import m1_six as g

    row = {"event": "a", "symbol": "s", "side": -1, "time": 100, "risk": 10, "draw": 0}
    legs = {
        ("a", 0): [
            {"weight": 0.1, "exit_time": 110, "j": 1, "net": 1},
            {"weight": 0.9, "exit_time": 119, "j": 2, "net": 2},
        ]
    }
    streams = {
        "s": (np.array([100, 110, 111, 120]), np.array([10.0, 1.0, 2.0, 10.0]), None)
    }
    result = g.cashflows([row], legs, streams, 100, True)[0]
    assert abs(result["net_r"] - 2.18) < 1e-10
    assert g.cashflows([row], legs, streams, 101, True) == []
    assert abs(g.cashflows([row], legs, streams, 101, False)[0]["net_r"] - 1.9) < 1e-10


def test_marked_group_drawdown_includes_open_trade_and_roundtrip_fees():
    from yoyo.research_workspace.spike_goal import m1_six as g

    prices = np.array([100.0, 100.0, 84.0, 106.0, 115.0])
    grid = np.arange(5) * g.o.FIVE
    market = {"s": (prices, np.zeros(5))}
    legs = [
        {
            "weight": w,
            "net": v,
            "gross": v,
            "fees": 0,
            "friction": 0,
            "funding": 0,
            "j": j,
        }
        for w, v, j in [(0.1, 0.6, 3), (0.9, 1.5, 4)]
    ]
    t = {
        "i": 1,
        "last": 4,
        "symbol": "s",
        "risk": 10.0,
        "net_r": 1.41,
        "event": "a",
        "price": 100.0,
        "score": 1,
        "model": "M1-A",
        "legs": legs,
        "side": 1,
    }
    filled = g.x.alloc.allocate([t], market, grid, sample_at=slice(None))
    a = filled["accepted"][0]
    trade = {
        **a,
        **filled["components"],
        "control": None,
        "same_stage": None,
        "net_r": 1.41,
    }
    m, curve = g.breakout([trade], {"a": g.contribution(t, a, market)}, grid)
    np.testing.assert_allclose(curve, filled["sampled_equity"])
    assert m["max_dd"] > 0.016 and m["net"] > 0 and m["payoff"] is None
    assert g.breakout([], {}, grid)[0]["win_rate"] is None


def test_funding_cutoff_does_not_bridge_gaps():
    from yoyo.research_workspace.spike_goal import m1_six as g

    paid = {s: [(si.END - n * si.STEP, 0.0) for n in (0, 1, 2, 4)] for s in si.CORE}
    assert g.cutoff(paid) == si.END - 2 * si.STEP


def test_funding_bridge_requires_no_potential_exposure():
    from yoyo.research_workspace.spike_goal import m1_six as g

    start = si.o.millis("2022-01-16") + 2 * si.STEP
    gap = si.o.millis("2022-02-25") + si.STEP
    paid = {
        s: [(t, 0.0) for t in range(start, si.END + 1, si.STEP) if t != gap]
        for s in si.CORE
    }
    assert g.funding_window(paid, [])[0] == start
    example = {
        "entry_time": gap - si.STEP,
        "expires": gap + si.STEP,
        "symbol": si.CORE[0],
    }
    assert g.funding_window(paid, [example])[0] == gap + si.STEP
