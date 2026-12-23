"""Synthetic contracts for independent 5m, 15m and 1h M1 observations."""

import pytest

from yoyo.research_workspace.spike_goal import m1_three_clocks as study

HOUR_MS = 60 * 60 * 1000
FIVE_MS = 5 * 60 * 1000


def touch_event(model="M1-A"):
    if model == "M1-A":
        side, mon_high, mon_low, sweep, retest = 1, 110.0, 100.0, 98.0, 100.0
    else:
        side, mon_high, mon_low, sweep, retest = -1, 110.0, 100.0, 112.0, 110.0

    edge_ms = 10 * HOUR_MS
    return {
        "clock": "15m",
        "model": model,
        "side": side,
        "edge_ms": edge_ms,
        "origin": edge_ms + 15 * 60 * 1000,
        "msb": edge_ms + 30 * 60 * 1000,
        "first_retest_ms": edge_ms + 35 * 60 * 1000,
        "plan_time": edge_ms + 45 * 60 * 1000,
        "t": edge_ms + HOUR_MS,
        "mon_high": mon_high,
        "mon_low": mon_low,
        "sweep_price": sweep,
        "first_retest_price": retest,
    }


@pytest.mark.parametrize("model", ["M1-A", "M1-B"])
def test_first_touch_includes_exact_monday_edge_and_ignores_later_fields(model):
    q = touch_event(model)
    q["tp_pct"] = 25.0
    q["retest_price"] = q["sweep_price"]

    assert study.first_touch(q) is True


@pytest.mark.parametrize(
    ("model", "price_key", "price"),
    [
        ("M1-A", "first_retest_price", 101.0),
        ("M1-A", "first_retest_price", 98.0),
        ("M1-B", "first_retest_price", 109.0),
        ("M1-B", "first_retest_price", 112.0),
    ],
)
def test_first_touch_uses_original_wick_and_excludes_sweep_extreme(
    model, price_key, price
):
    q = touch_event(model)
    q[price_key] = price
    q["tp_pct"] = 99.0
    q["retest_price"] = 100.0 if model == "M1-A" else 110.0

    assert study.first_touch(q) is False


@pytest.mark.parametrize("model", ["M1-A", "M1-B"])
def test_first_touch_rejects_wick_after_initial_plan(model):
    q = touch_event(model)
    q["first_retest_ms"] = q["plan_time"] + 1

    # Invalid source chronology must abort rather than suppress a signal.
    with pytest.raises(AssertionError):
        study.first_touch(q)


def selected_row(clock, t, model="M1-A", *, origin_offset=0):
    side = 1 if model == "M1-A" else -1
    stop, mid, target = (98.0, 105.0, 110.0) if side == 1 else (112.0, 105.0, 100.0)
    return {
        "clock": clock,
        "model": model,
        "side": side,
        "symbol": "ETH",
        "week": "week-1",
        "period": "primary",
        "origin": 10 * HOUR_MS + origin_offset,
        "stop": stop,
        "mid": mid,
        "target": target,
        "expires": 20 * HOUR_MS,
        "t": t * HOUR_MS,
        "close": 103.0 if side == 1 else 107.0,
        "entry": 103.5 if side == 1 else 106.5,
        "entry_time": t * HOUR_MS + FIVE_MS,
        "levels": [stop, mid, target],
        "exits": [(t * HOUR_MS + 2 * FIVE_MS, mid, 4)],
    }


def three_rows(times=(13, 12, 14), model="M1-A"):
    q = selected_row("15m", times[0], model, origin_offset=60_000)
    f = selected_row("5m", times[1], model, origin_offset=120_000)
    h = selected_row("1h", times[2], model, origin_offset=180_000)
    return q, f, h


@pytest.mark.parametrize("model", ["M1-A", "M1-B"])
@pytest.mark.parametrize(
    ("times", "winner"),
    [
        ((14, 13, 12), "q"),
        ((13, 14, 12), "f"),
        ((13, 12, 14), "h"),
        ((14, 13, 14), "q"),
        ((14, 14, 13), "q"),
        ((13, 14, 14), "h"),
        ((14, 14, 14), "q"),
    ],
)
def test_select_uses_latest_confirmation_and_documented_tie_priority(
    model, times, winner
):
    q, f, h = three_rows(times, model)

    chosen = study.select(q, f, h)

    assert chosen is {"q": q, "f": f, "h": h}[winner]
    assert chosen["t"] == max(row["t"] for row in (q, f, h))
    assert chosen["entry_time"] == chosen["t"] + FIVE_MS


def test_select_accepts_different_origins_inside_the_same_hour_bucket():
    q, f, h = three_rows()

    assert study.select(q, f, h) is h


def test_select_keeps_the_latest_skipped_row_without_falling_back():
    q, f, h = three_rows((14, 15, 13))
    f.update(skip="insufficient_room")
    for key in ("entry", "entry_time", "levels", "exits"):
        f.pop(key)

    assert study.select(q, f, h) is f
    assert f["skip"] == "insufficient_room"


@pytest.mark.parametrize(
    ("row_name", "field", "value"),
    [
        ("q", "clock", "5m"),
        ("f", "clock", "15m"),
        ("h", "clock", "15m"),
        ("f", "model", "M1-B"),
        ("h", "side", -1),
        ("f", "symbol", "BTC"),
        ("h", "week", "week-2"),
        ("f", "period", "secondary"),
    ],
)
def test_select_rejects_mismatched_clock_or_event_identity(row_name, field, value):
    q, f, h = three_rows()
    {"q": q, "f": f, "h": h}[row_name][field] = value

    with pytest.raises(AssertionError):
        study.select(q, f, h)


@pytest.mark.parametrize(
    ("row_name", "field", "value"),
    [
        ("f", "origin", 11 * HOUR_MS),
        ("h", "origin", 11 * HOUR_MS),
        ("f", "stop", 98.1),
        ("h", "mid", 104.9),
        ("f", "target", 109.9),
        ("h", "expires", 21 * HOUR_MS),
    ],
)
def test_select_rejects_mismatched_sweep_bucket_or_geometry(row_name, field, value):
    q, f, h = three_rows()
    {"q": q, "f": f, "h": h}[row_name][field] = value

    with pytest.raises(AssertionError):
        study.select(q, f, h)
