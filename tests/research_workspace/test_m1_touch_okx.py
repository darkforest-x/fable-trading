from __future__ import annotations

import hashlib
import sqlite3

import numpy as np
import pytest

from yoyo.research_workspace import m1_touch_okx

BAR_MS = m1_touch_okx.BAR_MS
BASE_MS = 1_700_000_100_000


def _database(path, rows):
    db = sqlite3.connect(path)
    db.execute(
        """CREATE TABLE candles (
               period TEXT, t INTEGER, o REAL, h REAL, l REAL, c REAL, v REAL
           )"""
    )
    db.executemany("INSERT INTO candles VALUES ('5m', ?, ?, ?, ?, ?, 1.0)", rows)
    db.commit()
    db.close()


def test_instrument_ticks_are_complete_offline_okx_snapshot():
    got = m1_touch_okx.instruments()

    assert len(got) == 26
    assert "XAU-USDT-SWAP" not in got
    assert got["BTC-USDT-SWAP"] == (0.1, 1)
    assert got["PEPE-USDT-SWAP"] == (1e-10, 10)
    assert got["NIGHT-USDT-SWAP"] == (1e-6, 6)
    assert got["YB-USDT-SWAP"] == (1e-5, 5)
    assert m1_touch_okx.TICK_SOURCE_URL == (
        "https://www.okx.com/api/v5/public/instruments?instType=SWAP"
    )
    assert m1_touch_okx.TICK_SOURCE_CAPTURED_AT_UTC == "2026-12-14T14:58:32Z"


def test_load_keeps_gaps_returns_raw_float64_and_filters_by_complete_close(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(m1_touch_okx, "FULL_HISTORY_DIR", tmp_path)
    path = tmp_path / "BTC-USDT-SWAP.sqlite3"
    _database(
        path,
        [
            (BASE_MS, 100.0, 102.0, 99.0, 101.0),
            (BASE_MS + BAR_MS, 101.0, 103.0, 100.0, 102.0),
            # Deliberate missing 5m interval at BASE_MS + 2 * BAR_MS.
            (BASE_MS + 3 * BAR_MS, 102.0, 104.0, 101.0, 103.0),
            # Its close is beyond end_ms and must not be returned.
            (BASE_MS + 4 * BAR_MS, 103.0, 105.0, 102.0, 104.0),
        ],
    )
    before = hashlib.sha256(path.read_bytes()).hexdigest()

    timestamps, (open_, high, low, close) = m1_touch_okx.load(
        "BTC", BASE_MS + BAR_MS, BASE_MS + 4 * BAR_MS
    )

    np.testing.assert_array_equal(timestamps, [BASE_MS + BAR_MS, BASE_MS + 3 * BAR_MS])
    np.testing.assert_array_equal(open_, [101.0, 102.0])
    np.testing.assert_array_equal(high, [103.0, 104.0])
    np.testing.assert_array_equal(low, [100.0, 101.0])
    np.testing.assert_array_equal(close, [102.0, 103.0])
    assert timestamps.dtype == np.int64
    assert all(values.dtype == np.float64 for values in (open_, high, low, close))
    assert timestamps[1] - timestamps[0] == 2 * BAR_MS
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before


@pytest.mark.parametrize(
    "rows, message",
    [
        (
            [
                (BASE_MS, 100.0, 102.0, 99.0, 101.0),
                (BASE_MS, 100.0, 103.0, 99.0, 102.0),
            ],
            "duplicate 5m timestamp",
        ),
        ([(BASE_MS, 100.0, 102.0, 0.0, 101.0)], "non-positive"),
        ([(BASE_MS, 100.0, 99.0, 98.0, 101.0)], "impossible 5m high"),
    ],
)
def test_load_fails_explicitly_on_bad_candle_rows(tmp_path, monkeypatch, rows, message):
    monkeypatch.setattr(m1_touch_okx, "FULL_HISTORY_DIR", tmp_path)
    _database(tmp_path / "BTC-USDT-SWAP.sqlite3", rows)

    with pytest.raises(m1_touch_okx.CandleDataError, match=message):
        m1_touch_okx.load("BTC-USDT-SWAP", BASE_MS, BASE_MS + BAR_MS)


def test_load_rejects_unknown_contract_and_invalid_time_range(tmp_path, monkeypatch):
    monkeypatch.setattr(m1_touch_okx, "FULL_HISTORY_DIR", tmp_path)
    with pytest.raises(KeyError, match="unsupported OKX"):
        m1_touch_okx.load("XAU-USDT-SWAP", BASE_MS, BASE_MS + BAR_MS)
    with pytest.raises(ValueError, match="end_ms"):
        m1_touch_okx.load("BTC", BASE_MS + BAR_MS, BASE_MS)
    with pytest.raises(TypeError, match="integer Unix timestamp"):
        m1_touch_okx.load("BTC", float(BASE_MS), BASE_MS + BAR_MS)
