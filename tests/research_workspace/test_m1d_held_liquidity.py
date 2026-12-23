"""Funding timing and fixed-calendar tests for the earlier pooled replication."""

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import m1d_held_liquidity as q


def test_calendar_and_preregistration():
    cfg = q.config()
    assert cfg["dates_utc_exclusive"] == ["2023-06-01", "2023-12-01", "2024-06-01"]
    for n, pair in q.old().items():
        assert pair[1] is None
        assert (
            pair[0][0]["window"]
            == q.m.prior("inputs")["periods"][n]["windows"]["prior"]
        )


def test_same_close_payment_is_not_a_later_payment():
    f = q.o.FIVE
    x = np.array(
        [[-f, 100, 100, 100, 100], [0, 200, 200, 200, 200], [f, 220, 220, 220, 220]]
    )
    item = {
        "symbol": "A",
        "draw": 1,
        "time": 0,
        "price": 100,
        "i": 288,
        "last": 290,
        "side": -1,
        "risk": 10,
        "legs": [
            {
                "j": 289,
                "exit_time": f,
                "gross": 0,
                "fees": 0,
                "friction": 0,
                "funding": -0.01,
                "net": 0.01,
            },
            {
                "j": 290,
                "exit_time": 2 * f,
                "gross": 0,
                "fees": 0,
                "friction": 0,
                "funding": -0.03,
                "net": 0.03,
            },
        ],
    }
    src = {q.m.rule.window(item): ("test", x)}
    rates = {"A": {"prints": [[0, 0.001], [7000, 0.001], [f + 5000, 0.001]]}}
    marks, _ = q.market({"window": [0, 2 * f]}, [item], rates, src)
    px, rate = marks["A"]
    assert (px * rate)[288:].tolist() == pytest.approx([0.1, 0.1, 0.2])
    rates["A"]["prints"][2][0] = f
    with pytest.raises(AssertionError):
        q.market({"window": [0, 2 * f]}, [item], rates, src)


def test_ranking_requires_every_symbol():
    with pytest.raises(AssertionError):
        q.weeks({})
