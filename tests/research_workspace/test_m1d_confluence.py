"""Causality, selection and funding invariants for research-only M1-D."""

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import m1d_confluence as m


def test_reference_clocks_ignore_future_and_incomplete_hour():
    t = m.HOUR * 9 + m.o.QUARTER
    bars = np.tile([0.0, 10.0, 12.0, 8.0, 9.0], (114, 1))
    bars[:, 0] = np.arange(len(bars)) * m.o.FIVE
    r = {
        "t": t,
        "close": 9.0,
        "high": 10.0,
        "extreme": 13.0,
        "line": 11.0,
        "low": 5.0,
        "stop": 14.0,
    }
    bars[95, 4] = 8.7
    bars[107, 4] = 9.2
    f = m.features(r, bars)
    assert f[3:5] == [9.2, 8.7] and f[6] == 8.7
    bars[111:, 1:] = 888.0
    assert m.features(r, bars) == f
    bars[106, 0] += 1
    with pytest.raises(AssertionError):
        m.features(r, bars)


def test_strict_gate_and_no_automatic_fallback():
    def example(win=14, net=(3.0, 4.0), random=1004.0):
        return {
            "all": {
                "trades": 20,
                "win": win,
                "max_dd": 0.15,
                "counts": [10, 10],
                "half_net": net,
                "end": 1007.0,
            },
            "matched": {"end": 1007.0},
            "random1": {"end": random},
            "random2": {"end": random},
        }

    dev = {r: example(13) for r in m.RULES}
    dev["base"] = example(20)
    dev["h4_bear"] = example(net=(-1.0, 20.0))
    dev["m5_bear"] = example(random=1007.0)
    assert m.choose(dev) is None
    dev["h1_bear"] = example()
    dev["far_room"] = example(net=(2.0, 10.0))
    assert m.choose(dev) == "h1_bear"


def test_clock_agreement_needs_both_bearish_and_wick_gate_is_strict():
    args = [
        10.0,
        9.0,
        10.0,
        9.0,
        9.0,
        8.0,
        9.0,
        10.0,
        10.0,
        11.0,
        12.0,
        12.0,
        7.0,
        11.0,
    ]

    def passes(k):
        return m.condition(*args, m.RULES.index(k))

    assert passes("m5_h1_bear") and passes("far_room")
    assert not passes("sweep_extension")
    args[3] = 10.0
    assert not passes("m5_h1_bear")


def test_nav_compounding_and_peak_drawdown_across_flat_cut():
    def part(net):
        return {
            "end": 1000.0 + net,
            "components": {"net": net},
            "accepted": [{"event": "x", "net": net}],
            "trades": 1,
            "maximum_exposure": 0.5,
            "skips": [],
        }

    frames = []
    for i, nav in enumerate(([1000.0, 1200.0, 1100.0], [1000.0, 900.0, 1050.0])):
        grid = (np.arange(-288, 3) + 2 * i) * m.o.FIVE + 1733011200000
        frames.append((grid, np.pad(np.array(nav), (288, 0))))
    a = m.aggregate(
        [part(100.0), part(50.0)], frames, {"x": {"week": "2024-12-02", "symbol": "X"}}
    )
    assert a["end"] == pytest.approx(1155.0)
    assert a["max_dd"] == pytest.approx(1 - 990 / 1200)
    assert sum(a["monthly"].values()) == pytest.approx(155.0)
