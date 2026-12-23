import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import m1_five_fifteen as study

F = study.FIVE


def make(side=1):
    sweep = 90 if side == 1 else 110
    q = {
        "model": "M1-A" if side == 1 else "M1-B",
        "symbol": "ETH",
        "week": "w",
        "side": side,
        "stop": sweep * (0.9985 if side == 1 else 1.0015),
        "sweep_price": sweep,
        "period": "primary",
        "week_start": 0,
        "week_end": 100 * F,
        "expires": 100 * F,
        "origin": 3 * F,
        "edge_ms": F,
        "msb": 6 * F,
        "first_retest_ms": 6 * F,
        "first_retest_price": 100 - side,
        "plan_time": 6 * F,
        "clock": "15m",
        "t": 9 * F,
        "mon_high": 102,
        "mon_low": 98,
        "mid": 100,
        "target": 100 + 2 * side,
        "close": 100,
    }
    b = {
        **q,
        "clock": "5m",
        "origin": 4 * F,
        "t": 8 * F,
        "plan_time": 7 * F,
        "reference": 100,
    }
    bars = np.array([[i * F, 100, 101, 99, 100] for i in range(4, 8)], dtype=float)
    bars[0, 3 if side == 1 else 2] = sweep
    bars[-1, 3 if side == 1 else 2] = 100 - 2 * side
    return q, b, bars


@pytest.mark.parametrize("side", [-1, 1])
def test_first_wick_is_directional_and_independent(side):
    q, b, bars = make(side)
    flags = study.classify(q, b, bars)
    assert flags["5m"] and not flags["15m"]
    assert flags["wick_ms"] == b["plan_time"]
    bars[-1, 3 if side == 1 else 2] = q["sweep_price"]
    assert not study.classify(q, b, bars)["5m"]


@pytest.mark.parametrize(
    ("at", "kind", "choice"),
    [(8, "5m_first", "15m"), (9, "same", "15m"), (10, "15m_first", "5m")],
)
def test_wait_for_both_times_and_do_not_use_future_tp(at, kind, choice):
    q, b, _ = make()
    b.update(t=at * F, tp_pct=-10)
    q.update(tp_pct=0, chart_touch="inside")
    [(_, _, timing, chosen)] = study.pair([q], [b])
    assert timing == kind and chosen["clock"] == choice
    assert chosen["t"] == max(q["t"], b["t"])


def test_different_sweep_in_same_week_is_not_confluence():
    q, b, _ = make()
    assert not list(
        study.pair([q], [dict(b, origin=6 * F), dict(b, stop=b["stop"] + 1)])
    )


def test_invalid_prefix_or_post_plan_extreme():
    q, b, bars = make()
    with pytest.raises(AssertionError):
        study.classify(q, b, bars[1:])
    b["plan_time"] = 6 * F
    assert not study.classify(q, b, bars)["5m"]
    with pytest.raises(AssertionError):
        study.classify(q, b, np.vstack([bars, bars[-1]]))
