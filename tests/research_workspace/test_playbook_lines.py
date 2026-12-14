from __future__ import annotations

import pytest

from yoyo.research_workspace.playbook_lines import (
    FIFTEEN_MINUTES,
    FOUR_HOURS,
    ONE_HOUR,
    LineTracker,
    _trendline,
)


def candle(
    start, period, *, o=95.0, h=100.0, l=90.0, c=95.0, v=100.0, rv=1.0, string_ema=False
):
    ema = {"20": 95.0, "50": 94.0} if string_ema else {20: 95.0, 50: 94.0}
    return {
        "t": start,
        "end": start + period,
        "o": o,
        "h": h,
        "l": l,
        "c": c,
        "v": v,
        "rv": rv,
        **ema,
    }


def rising_support_break(*, close=82.0):
    bars = []
    for i in range(14):
        low = {3: 80.0, 8: 84.0}.get(i, 90.0)
        value = close if i == 13 else 95.0
        bars.append(
            candle(
                i * FOUR_HOURS,
                FOUR_HOURS,
                o=value,
                h=100.0,
                l=low,
                c=value,
                string_ema=True,
            )
        )
    return bars


def hour_for(end):
    start = end - ONE_HOUR
    return candle(start, ONE_HOUR, string_ema=True)


def test_three_right_bars_are_required_before_4h_swing_line_is_visible():
    bars = []
    for i in range(13):
        high = {3: 112.0, 8: 108.0}.get(i, 100.0)
        bars.append(candle(i * FOUR_HOURS, FOUR_HOURS, h=high, string_ema=(i % 2 == 0)))

    assert _trendline(bars[:11], 1, bars[10]["end"]) is None
    line = _trendline(bars[:12], 1, bars[11]["end"])

    assert line is not None
    assert line["a_t"] == bars[3]["t"]
    assert line["b_t"] == bars[8]["t"]
    assert line["slope"] < 0


def test_m2c_retest_then_independent_volume_break_emits_chart_levels():
    tracker = LineTracker()
    h4 = rising_support_break()
    break_end = h4[-1]["end"]
    h1 = [hour_for(break_end + FIFTEEN_MINUTES)]
    retest = candle(break_end, FIFTEEN_MINUTES, o=89.0, h=89.1, l=88.2, c=88.7, rv=0.5)
    events = tracker.step(h4, h1, [retest])
    assert [event["stage"] for event in events] == ["watch", "retest"]
    assert events[0]["model"] == "M2-C" and events[0]["side"] == -1
    assert "4H" in events[0]["reason"] and "line" in events[0]["reason"]
    assert "rv20 0.500" in events[1]["reason"]

    base1 = candle(
        retest["end"], FIFTEEN_MINUTES, o=88.4, h=88.6, l=87.0, c=88.2, rv=0.6
    )
    assert tracker.step(h4, [hour_for(base1["end"])], [base1]) == []
    base2 = candle(
        base1["end"], FIFTEEN_MINUTES, o=87.8, h=88.4, l=86.7, c=87.3, rv=0.7
    )
    assert tracker.step(h4, [hour_for(base2["end"])], [base2]) == []
    launch = candle(
        base2["end"], FIFTEEN_MINUTES, o=87.0, h=87.5, l=86.2, c=86.5, rv=1.4
    )

    review = tracker.step(h4, [hour_for(launch["end"])], [launch])

    assert len(review) == 1
    event = review[0]
    assert (event["model"], event["side"], event["stage"]) == ("M2-C", -1, "review")
    assert event["msb"] == pytest.approx(86.7)
    assert event["stop"] == pytest.approx(89.1)
    assert event["target"] == pytest.approx(80.0)
    assert "rv20 1.400 > base mean 0.600" in event["reason"]
    assert (
        tracker.step(
            h4,
            [hour_for(launch["end"] + FIFTEEN_MINUTES)],
            [candle(launch["end"], FIFTEEN_MINUTES, rv=2.0)],
        )
        == []
    )


def test_break_beyond_eight_percent_cancels_and_does_not_retroactively_scan_q():
    h4 = rising_support_break(close=75.0)
    break_end = h4[-1]["end"]
    q_history = [
        candle(t, FIFTEEN_MINUTES)
        for t in range(0, break_end + FIFTEEN_MINUTES, FIFTEEN_MINUTES)
    ]
    tracker = LineTracker()
    # Initial call gets a history by contract, but only the current q bar is scanned.
    events = tracker.step(h4, [hour_for(q_history[-1]["end"])], q_history)

    assert len(events) == 1
    assert events[0]["model"] == "M2-C"
    assert events[0]["stage"] == "cancel"
    assert "exceeds 8%" in events[0]["reason"]
    assert all(event["end"] <= q_history[-1]["end"] for event in events)


def test_higher_timeframe_input_cannot_extend_past_closed_15m_clock():
    q = candle(0, FIFTEEN_MINUTES)
    h4 = [candle(0, FOUR_HOURS)]

    with pytest.raises(ValueError, match="extends beyond"):
        LineTracker().step(h4, [], [q])
