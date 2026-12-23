import pytest

from yoyo.research_workspace.spike_goal import m1b_confirm as run


def row(clock="15m", offset=0):
    step = run.QUARTER
    t = (12 + offset) * step
    stop = 102 * 1.0015
    return {
        "clock": clock,
        "arm": "V3",
        "model": "M1-B",
        "side": -1,
        "symbol": "ETH",
        "week": "w",
        "period": "primary",
        "event": clock,
        "other_event": "1h" if clock == "15m" else "15m",
        "missed": False,
        "origin": 4 * step,
        "edge_ms": step,
        "msb": 6 * step,
        "first_retest_ms": 7 * step,
        "first_retest_price": 100,
        "mon_high": 100,
        "mon_low": 90,
        "sweep_price": 102,
        "plan_time": t - step,
        "t": t,
        "score": 80,
        "expires": 50 * step,
        "stop": stop,
        "mid": 95,
        "target": 90,
        "close": 100,
        "entry": 99,
        "entry_time": t + run.FIVE,
        "levels": [stop, 95, 90],
        "net_r": 0.5,
        "exits": [(t + 2 * run.FIVE, 95, 4), (t + 3 * run.FIVE, 90, 4)],
    }


@pytest.mark.parametrize(("delta", "group"), [(0, "same"), (-1, "early"), (8, "late")])
def test_order_uses_later_event_and_next_quote(delta, group):
    q, h = row(), row("1h", delta)
    h["first_retest_price"] = 98
    q["tp_pct"] = 0
    q["retest_price"] = 110
    [(a, b, kind, chosen)] = run.pairs([q], [h], 0.002)
    assert kind == group
    assert chosen is (b if delta > 0 else a)
    assert chosen["entry_time"] == max(q["t"], h["t"]) + run.FIVE


def test_no_future_wick_or_tp_can_repair_an_invalid_triple():
    q = row()
    q.update(first_retest_price=102, retest_price=101, tp_pct=20)
    assert not run.pairs([q], [row("1h")], 0.002)
    q.update(first_retest_price=99)
    assert not run.triple(q)


def test_delayed_plan_without_room_does_not_fall_back_to_early_fill():
    h = row("1h", 3)
    h.update(close=94, skip="insufficient_room")
    for key in ("entry", "entry_time", "levels", "net_r", "exits"):
        del h[key]
    [(_, _, _, order)] = run.pairs([row()], [h], 0.002)
    assert order["skip"] == "insufficient_room" and "net_r" not in order


@pytest.mark.parametrize("key", ["entry_time", "mid", "target", "expires", "stop"])
def test_misaligned_archived_tickets_fail_closed(key):
    h = row("1h", 6)
    h[key] += 1
    with pytest.raises(AssertionError):
        run.pairs([row()], [h], 0.002)
