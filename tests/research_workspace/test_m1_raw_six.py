"""Reusing the first executable desk signals must only change admission."""

from collections import Counter

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import m1_raw_six as raw


def test_release_gates_keeps_original_signal_fields():
    doc = raw.read("signal-audit")
    rows = raw.admit(doc)["rows"]
    assert Counter(v["model"] for v in rows) == {
        "M1-A": 114,
        "M1-B": 96,
        "M1-C": 89,
        "M1-D": 109,
    }
    assert all(r["admitted"] and r["gate"] == "original" for r in rows)
    assert sum(t["admitted"] for t in doc["rows"]) == 136
    for old, new in zip(doc["rows"], rows):
        assert old["admitted"] == new["previous_admitted"]
        assert old["gate"] == new["previous_gate"]
        assert all(old[k] == new[k] for k in old if k not in {"admitted", "gate"})
    assert sum(r["recovery"] and r["model"] == "M1-D" for r in rows) == 34


def test_original_prices_and_control_clocks_are_pinned():
    rows = [
        {
            "event": "old",
            "previous_admitted": True,
            "entry_time": 10,
            "expires": 20,
            "entry": 100,
        },
        {"event": "new", "previous_admitted": False},
    ]
    old = {
        "event": "old",
        "score": 80,
        "symbol": "s",
        "draw": 0,
        "time": 10,
        "price": 100,
        "i": 0,
        "end_i": 1,
        "legs": [{}, {}],
        "last": 1,
        "net_r": -1,
    }
    control = dict(old, draw=1, time=30, price=101, i=2, end_i=3)
    inc = {"event": "new", "score": 90, "draw": 0, "i": 0}
    grid = np.array([10, 20, 30, 40])
    prices = {
        "s": np.array([[0, 0, 0, 100], [0, 0, 0, 100], [0, 0, 0, 101], [0, 0, 0, 101]])
    }
    orders = raw.join_orders(rows, [old, control], [inc], grid, prices)
    assert [p["event"] for p in orders] == ["new", "old", "old"]
    assert orders[-1]["time"] == 30 and orders[-1]["draw"] == 1
    assert all("legs" not in p for p in orders)
    with pytest.raises(AssertionError):
        raw.join_orders(rows, [old, dict(control, price=105)], [inc], grid, prices)
    with pytest.raises(AssertionError):
        raw.join_orders(rows, [old], [inc, inc], grid, prices)


def test_funding_boundary_exit_and_eligibility_unchanged():
    cfg, meta = raw.parent()
    assert cfg["plan"] == {key: [0.1, "stop", 1.0] for key in "ABCD"}
    assert not cfg["training_eligible"] and not cfg["production_eligible"]
    doc = raw.admit(raw.read("signal-audit"))
    start, missing = raw.base.funding_window(doc["paid"], doc["rows"])
    assert raw.base.instant(start) == meta["charged_from"]
    assert missing == meta["unpriced_slots"]
    assert sum(v["t"] >= start for v in doc["rows"]) == 291
    old = raw.read("execution")
    assert not old["alternative"]
    assert {r["event"] for r in doc["rows"] if r["previous_admitted"]} == {
        t["event"] for t in old["receipts"][raw.base.BASE] if not t["draw"]
    }
