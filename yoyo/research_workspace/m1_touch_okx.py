"""Read-only input adapter for local native OKX USDT-swap 5m history.

The candles come from the existing ImpulseMonitor full-history SQLite files and
are read with SQLite ``mode=ro``. Instrument ticks are an offline snapshot from
OKX's public ``GET /api/v5/public/instruments?instType=SWAP`` endpoint captured
at ``2026-12-14T14:58:32Z``. The adapter does not fetch or write market data.
"""

from __future__ import annotations

import sqlite3
import time
from decimal import Decimal
from numbers import Integral
from pathlib import Path

import numpy as np

FULL_HISTORY_DIR = Path(
    "/Users/zhangzc/Library/Application Support/Fable/ImpulseMonitor/full-history"
)
TICK_SOURCE_URL = "https://www.okx.com/api/v5/public/instruments?instType=SWAP"
TICK_SOURCE_CAPTURED_AT_UTC = "2026-12-14T14:58:32Z"
BAR_MS = 5 * 60 * 1000

_TICK_SIZES = {
    "AAVE-USDT-SWAP": "0.01",
    "ADA-USDT-SWAP": "0.0001",
    "AVAX-USDT-SWAP": "0.001",
    "BNB-USDT-SWAP": "0.01",
    "BTC-USDT-SWAP": "0.1",
    "DOGE-USDT-SWAP": "0.00001",
    "ENA-USDT-SWAP": "0.00001",
    "ETH-USDT-SWAP": "0.01",
    "HYPE-USDT-SWAP": "0.001",
    "INJ-USDT-SWAP": "0.001",
    "LINK-USDT-SWAP": "0.001",
    "LTC-USDT-SWAP": "0.01",
    "MOODENG-USDT-SWAP": "0.00001",
    "NIGHT-USDT-SWAP": "0.000001",
    "PEPE-USDT-SWAP": "0.0000000001",
    "PIPPIN-USDT-SWAP": "0.000001",
    "SOL-USDT-SWAP": "0.01",
    "SUI-USDT-SWAP": "0.0001",
    "TRUMP-USDT-SWAP": "0.0001",
    "TRX-USDT-SWAP": "0.00001",
    "UNI-USDT-SWAP": "0.001",
    "VVV-USDT-SWAP": "0.001",
    "WIF-USDT-SWAP": "0.0001",
    "XRP-USDT-SWAP": "0.0001",
    "YB-USDT-SWAP": "0.00001",
    "ZEC-USDT-SWAP": "0.01",
}


def _tick_metadata(tick_text: str) -> tuple[float, int]:
    tick = Decimal(tick_text)
    return float(tick), max(0, -tick.as_tuple().exponent)


_INSTRUMENTS = {
    instrument: _tick_metadata(tick) for instrument, tick in _TICK_SIZES.items()
}

TimestampArray = np.ndarray
OhlcArrays = tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]


class CandleDataError(ValueError):
    """Raised when stored candles contain duplicate or invalid OHLC data."""


def instruments() -> dict[str, tuple[float, int]]:
    """Return the captured OKX tick size and price decimals for each contract."""
    return dict(_INSTRUMENTS)


def _contract_id(symbol: str) -> str:
    if not isinstance(symbol, str) or not symbol.strip():
        raise ValueError("symbol must be a non-empty OKX contract or base symbol")
    contract = symbol.strip().upper()
    if not contract.endswith("-USDT-SWAP"):
        contract += "-USDT-SWAP"
    if contract not in _INSTRUMENTS:
        raise KeyError(f"unsupported OKX USDT swap in this input snapshot: {contract}")
    return contract


def _range_value(name: str, value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, Integral):
        raise TypeError(f"{name} must be an integer Unix timestamp in milliseconds")
    return int(value)


def _readonly_connection(path: Path) -> sqlite3.Connection:
    uri = f"{path.resolve().as_uri()}?mode=ro"
    connection = sqlite3.connect(uri, uri=True, timeout=5)
    connection.execute("PRAGMA query_only=ON")
    return connection


def load(
    symbol: str,
    start_ms: int,
    end_ms: int,
) -> tuple[TimestampArray, OhlcArrays]:
    """Load complete native 5m bars in ``[start_ms, end_ms]``.

    ``timestamps`` are bar-open Unix milliseconds, sorted ascending. OHLC values
    are returned as raw float64 arrays in exchange price units. Rows are selected
    only when their 5-minute close is at or before both ``end_ms`` and the local
    read time. Missing intervals are kept as timestamp gaps; no bars are filled.

    Duplicate timestamps, non-finite/non-positive prices, and impossible OHLC
    ranges raise :class:`CandleDataError` instead of being removed or repaired.
    """
    contract = _contract_id(symbol)
    start = _range_value("start_ms", start_ms)
    end = _range_value("end_ms", end_ms)
    if end < start:
        raise ValueError("end_ms must be greater than or equal to start_ms")

    path = FULL_HISTORY_DIR / f"{contract}.sqlite3"
    if not path.is_file():
        raise FileNotFoundError(f"local full-history database is missing: {path}")

    closed_through_ms = min(end, time.time_ns() // 1_000_000)
    connection = _readonly_connection(path)
    try:
        # Pin one SQLite read snapshot so count and rows cannot disagree while
        # the monitor's background syncer appends candles.
        connection.execute("BEGIN")
        bounds = ("5m", start, BAR_MS, closed_through_ms)
        row_count = connection.execute(
            """SELECT COUNT(*) FROM candles
               WHERE period = ? AND t >= ? AND t + ? <= ?""",
            bounds,
        ).fetchone()[0]

        timestamps = np.empty(row_count, dtype=np.int64)
        ohlc = np.empty((row_count, 4), dtype=np.float64)
        cursor = connection.execute(
            """SELECT t, o, h, l, c FROM candles
               WHERE period = ? AND t >= ? AND t + ? <= ?
               ORDER BY t ASC""",
            bounds,
        )
        index = 0
        while rows := cursor.fetchmany(8192):
            for timestamp, open_, high, low, close in rows:
                if index >= row_count:
                    raise CandleDataError("candle rows changed inside a read snapshot")
                try:
                    numeric_timestamp = int(timestamp)
                    if numeric_timestamp != timestamp:
                        raise ValueError("timestamp is not an integer")
                    prices = (float(open_), float(high), float(low), float(close))
                except (TypeError, ValueError, OverflowError) as exc:
                    raise CandleDataError(
                        f"{contract} has a non-numeric candle at row {index}"
                    ) from exc
                timestamps[index] = numeric_timestamp
                ohlc[index] = prices
                index += 1

        if index != row_count:
            raise CandleDataError("candle rows changed inside a read snapshot")
    finally:
        connection.rollback()
        connection.close()

    if timestamps.size > 1 and np.any(timestamps[1:] == timestamps[:-1]):
        duplicated = int(
            timestamps[np.flatnonzero(timestamps[1:] == timestamps[:-1])[0]]
        )
        raise CandleDataError(f"{contract} has duplicate 5m timestamp {duplicated}")
    if not np.isfinite(ohlc).all():
        raise CandleDataError(f"{contract} has a non-finite 5m OHLC price")
    if np.any(ohlc <= 0):
        raise CandleDataError(f"{contract} has a non-positive 5m OHLC price")
    open_, high, low, close = ohlc.T
    if np.any(high < low) or np.any(high < open_) or np.any(high < close):
        raise CandleDataError(f"{contract} has an impossible 5m high price")
    if np.any(low > open_) or np.any(low > close):
        raise CandleDataError(f"{contract} has an impossible 5m low price")

    return timestamps, (open_, high, low, close)
