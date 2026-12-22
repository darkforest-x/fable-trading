"""Synthetic behavioral checks for native confirmed H1 SwingBox parity.

Parity spot-check: a temporary ``swiftc`` harness copied ``swingProfile``,
``computeATR``, and confirmed ``computeSwingBox`` from the local Swift file,
provided minimal model stubs, and disabled the optional provisional preview.
The same 36-bar fixture emitted ``1704189600000,1704196800000,100.0,110.0``.
The harness and copied Swift source lived only in a temporary directory; tests
remain pure Python and do not depend on uncommitted Swift source.
"""

import numpy as np
import pandas as pd
import pytest

from yoyo.research_workspace.spike_goal.position_boxes import HOUR_MS, boxes


BASE_MS = 1_704_067_200_000  # 2024-01-01 00:00 UTC


def swing_box_fixture() -> pd.DataFrame:
    count = 36
    ts = BASE_MS + np.arange(count, dtype=np.int64) * HOUR_MS
    opens = np.full(count, 105.0, dtype=np.float64)
    highs = np.full(count, 106.0, dtype=np.float64)
    lows = np.full(count, 104.0, dtype=np.float64)
    closes = np.full(count, 105.0, dtype=np.float64)

    # H1 -> intermediate L1 -> H2 confirms a horizontal 100-110 box at bar 33.
    highs[17] = 110.0
    lows[24] = 100.0
    highs[30] = 110.0

    # Two closed closes above the box invalidate it at bar 35's close.
    opens[34:36] = 111.0
    highs[34:36] = 113.0
    lows[34:36] = 110.0
    closes[34:36] = 112.0
    return pd.DataFrame(
        {"ts": ts, "open": opens, "high": highs, "low": lows, "close": closes}
    )


def test_confirmed_box_ready_and_two_close_invalidation_match_native_clock():
    hour = swing_box_fixture()
    assert boxes(hour) == [
        (BASE_MS + 34 * HOUR_MS, BASE_MS + 36 * HOUR_MS, 100.0, 110.0)
    ]


def test_output_is_stable_for_every_causal_prefix():
    hour = swing_box_fixture()
    complete = boxes(hour)

    for length in range(len(hour) + 1):
        prefix = hour.iloc[:length].reset_index(drop=True)
        end_ms = int(prefix["ts"].iloc[-1] + HOUR_MS) if length else 0
        expected = [
            (ready, invalidated if invalidated is not None and invalidated <= end_ms else None, low, high)
            for ready, invalidated, low, high in complete
            if ready <= end_ms
        ]
        assert boxes(prefix) == expected, f"prefix length {length} changed known anchors"


def test_gap_invalidates_at_next_open_and_resets_pivot_history():
    hour = swing_box_fixture().iloc[:35].copy()
    gap_row = swing_box_fixture().iloc[[35]].copy()
    gap_row["ts"] += HOUR_MS
    gapped = pd.concat([hour, gap_row], ignore_index=True)

    assert boxes(gapped) == [
        (BASE_MS + 34 * HOUR_MS, BASE_MS + 36 * HOUR_MS, 100.0, 110.0)
    ]


def test_short_or_malformed_input_is_not_silently_interpreted():
    assert boxes(swing_box_fixture().iloc[:16].reset_index(drop=True)) == []

    bad_index = swing_box_fixture().set_axis(range(1, 37))
    with pytest.raises(ValueError, match="RangeIndex"):
        boxes(bad_index)

    bad_candle = swing_box_fixture()
    bad_candle.loc[12, "low"] = 106.0
    with pytest.raises(ValueError, match="invalid OHLC"):
        boxes(bad_candle)
