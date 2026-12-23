import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import m1d_soph_week as sw


def test_single_recovered_week_and_no_other_symbol():
    cfg = sw.config()
    q = sw.setup(cfg, sw.w.feed.archived(sw.g.ROOT, sw.g.WEEKS))
    assert q["symbols"] == ["SOPH-USDT-SWAP"]
    assert q["active_weeks"] == {cfg["symbol"]: ["2026-09-14"]}
    assert [j["monday"] for j in q["schedule"]] == [True, False]


def test_only_use_subbars_visible_at_the_first_decision():
    t = sw.o.QUARTER
    row = {
        "t": t,
        "close": 98,
        "high": 100,
        "entry_time": t + sw.o.FIVE,
        "event": "X",
        "low": 92,
        "stop": 102,
    }
    x = np.array([[i * sw.o.FIVE, 98, 101 if i == 0 else 99, 97, 98] for i in range(4)])
    assert sw.gate(row, x)["held_weekly"]
    x[3, 1:] = 111
    assert sw.gate(row, x)["held_weekly"]
    x[1, 2] = 101
    x[1, 4] = 100
    assert sw.gate(row, x)["weekly"] and not sw.gate(row, x)["held_weekly"]
    x[1, 0] += 1
    with pytest.raises(AssertionError):
        sw.gate(row, x)
