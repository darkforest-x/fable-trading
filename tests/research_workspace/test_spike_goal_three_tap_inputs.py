"""Causal boundaries and side normalization for archived three-tap inputs."""
from contextlib import nullcontext

import pytest

from yoyo.monitor.full_history_store import aggregate_5m_candles
from yoyo.research_workspace.spike_goal import three_tap_inputs as study


def five_minute_prefix(msb):
    rows = []
    start = msb - 16 * study.HOUR
    for hour in range(16):
        close = 100.0 + hour
        high, low = close + 2.0, close - 2.0
        if hour == 15:  # The confirmation bar is intentionally much wider.
            high, low = close + 100.0, close - 100.0
        for quarter in range(12):
            stamp = start + hour * study.HOUR + quarter * study.FIVE
            rows.append((stamp, close, high, low, close, 1.0))
    return rows


class FakeForward:
    def __init__(self, rows):
        self.rows = rows
        self.read = None

    def connect(self, runtime, symbol):
        return nullcontext(object())

    def _read(self, db, symbol, period, step, start, end):
        self.read = (symbol, period, step, start, end)
        return [row for row in self.rows if start <= row[0] < end]

    @staticmethod
    def aggregate_5m_candles(rows, factor):
        return aggregate_5m_candles(rows, factor)


def test_context_reads_exclusive_msb_prefix_and_excludes_confirmation_tr():
    msb = 18 * study.HOUR
    fw = FakeForward(five_minute_prefix(msb))

    close, prior_tr = study._read_hourly_context(fw, object(), "ABC-USDT-SWAP", msb)

    assert fw.read == ("ABC-USDT-SWAP", "5m", study.FIVE,
                       msb - 16 * study.HOUR, msb)
    assert fw.rows[-1][0] < fw.read[-1]
    assert close == 115.0
    assert prior_tr == pytest.approx(4.0)


def test_strength_has_matching_long_and_short_magnitude_and_serializes():
    long_row = study._enrich(
        {"event": "long", "side": 1, "msb": 1},
        {"label": "Retest", "msb_price": 100.0}, "primary", (104.0, 2.0),
    )
    short_row = study._enrich(
        {"event": "short", "side": -1, "msb": 1},
        {"label": "Deep", "msb_price": 100.0}, "primary", (96.0, 2.0),
    )

    assert long_row["strength"] == pytest.approx(2.0)
    assert short_row["strength"] == pytest.approx(2.0)
    import json
    json.dumps([long_row, short_row], allow_nan=False)


@pytest.mark.parametrize("make_bad", [
    lambda bars: bars[:-1],
    lambda bars: [dict(bar, time=bar["time"] + study.HOUR) if i == 4 else bar
                  for i, bar in enumerate(bars)],
])
def test_misaligned_or_missing_hourly_context_is_rejected(make_bad):
    msb = 18 * study.HOUR
    start = msb - 16 * study.HOUR
    bars = []
    for index in range(16):
        close = 100.0 + index
        bars.append({"time": start + index * study.HOUR, "high": close + 2,
                     "low": close - 2, "close": close})

    with pytest.raises(ValueError):
        study._hourly_context(make_bad(bars), msb)


def test_non_hourly_confirmation_time_is_rejected():
    with pytest.raises(ValueError):
        study._hourly_context([], 18 * study.HOUR + study.FIVE)
