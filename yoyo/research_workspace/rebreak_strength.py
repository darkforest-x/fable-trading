"""Causal 24-hour relative strength from the shared main632 hourly candles.

For each signal, use the last hourly close available at confirm_close_ms minus
one hour. The return spans that close and the close 24 hours earlier, requiring
all 25 consecutive hourly candles. The market reference is the equal-weight
median of valid same-time main632 peers, excluding the signal symbol. Prices
are read directly from the shared files without tick rounding.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

HOUR = 3_600_000
RETURN_HOURS = 24
OUTPUT_COLUMNS = (
    "group_id",
    "vs_btc",
    "vs_market",
    "rs_breadth",
    "rs_return",
    "rs_btc",
    "rs_market",
)


def _returns_at(path: Path, end_open: np.ndarray) -> np.ndarray:
    """Return 24-hour changes at exact opening times, rejecting any window gap."""
    with np.load(path, allow_pickle=False) as candles:
        times = candles["ts"]
        close = candles["close"]
    if times.ndim != 1 or close.ndim != 1 or len(times) != len(close):
        raise ValueError(f"Invalid hourly arrays: {path}")
    if times.dtype.kind not in "iu" or np.any(np.diff(times) <= 0):
        raise ValueError(
            f"Hourly timestamps must be strictly increasing integers: {path}"
        )

    result = np.full(len(end_open), np.nan)
    if not len(times):
        return result
    offsets = np.arange(RETURN_HOURS, -1, -1, dtype=np.int64) * HOUR
    last = np.searchsorted(times, end_open)
    eligible = (last >= RETURN_HOURS) & (last < len(times))
    rows = np.flatnonzero(eligible)
    if not len(rows):
        return result
    indices = last[rows, None] - np.arange(RETURN_HOURS, -1, -1)
    expected = end_open[rows, None] - offsets
    prices = close[indices]
    valid = (times[indices] == expected).all(axis=1)
    valid &= (np.isfinite(prices) & (prices > 0)).all(axis=1)
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        change = prices[:, -1] / prices[:, 0] - 1.0
    valid &= np.isfinite(change)
    result[rows[valid]] = change[valid]
    return result


def strength_features(features: pd.DataFrame, shared: Path) -> pd.DataFrame:
    """Return causal relative-strength columns in input row order.

    Inputs are group_id, symbol and confirm_close_ms. Hourly timestamps denote
    candle opens. The cutoff is confirm_close_ms minus one hour, rounded down
    to a UTC hour when necessary. rs_return, rs_btc and rs_market are fractional
    24-hour returns. vs_btc and vs_market are differences in those returns.
    rs_breadth counts valid peers excluding the symbol, even when the symbol
    itself lacks a complete window. Missing windows yield NaN. BTC versus
    itself is undefined. A missing source file or unknown symbol is an error.
    """
    required = {"group_id", "symbol", "confirm_close_ms"}
    if not required.issubset(features.columns):
        raise ValueError(
            f"Missing feature columns: {sorted(required - set(features.columns))}"
        )
    if features.empty:
        return pd.DataFrame(columns=OUTPUT_COLUMNS)
    if features[list(required)].isna().any().any():
        raise ValueError("Signal identifiers and timestamps must be present")

    raw_confirm = pd.to_numeric(features["confirm_close_ms"], errors="raise").to_numpy()
    if not np.isfinite(raw_confirm).all() or np.any(
        raw_confirm != np.floor(raw_confirm)
    ):
        raise ValueError("Signal timestamps must be integer milliseconds")
    confirm = raw_confirm.astype(np.int64)
    cutoff = ((confirm - HOUR) // HOUR) * HOUR
    # A candle closing at the cutoff opened one hour earlier.
    end_open, time_index = np.unique(cutoff - HOUR, return_inverse=True)

    shared = Path(shared)
    manifest = pd.read_csv(shared / "universe_manifest.csv", usecols=["symbol", "pool"])
    symbols = manifest.loc[manifest["pool"].eq("main632"), "symbol"].tolist()
    if not symbols or len(set(symbols)) != len(symbols) or "BTCUSDT" not in symbols:
        raise ValueError("Invalid main632 universe or missing BTCUSDT")
    symbol_index = {symbol: i for i, symbol in enumerate(symbols)}
    unknown = set(features["symbol"]) - set(symbol_index)
    if unknown:
        raise ValueError(f"Signals outside main632: {sorted(unknown)}")

    returns = np.column_stack(
        [
            _returns_at(shared / "data_1h" / f"{symbol}.npz", end_open)
            for symbol in symbols
        ]
    )
    target_index = features["symbol"].map(symbol_index).to_numpy(dtype=int)
    target = returns[time_index, target_index]
    btc = returns[time_index, symbol_index["BTCUSDT"]]
    market = np.full(len(features), np.nan)
    breadth = np.zeros(len(features), dtype=int)
    for row, (t, target_col) in enumerate(zip(time_index, target_index)):
        peer = returns[t].copy()
        peer[target_col] = np.nan
        valid = peer[np.isfinite(peer)]
        breadth[row] = len(valid)
        if len(valid):
            market[row] = np.median(valid)
    versus_btc = target - btc
    versus_btc[target_index == symbol_index["BTCUSDT"]] = np.nan
    return pd.DataFrame(
        {
            "group_id": features["group_id"].to_numpy(),
            "vs_btc": versus_btc,
            "vs_market": target - market,
            "rs_breadth": breadth,
            "rs_return": target,
            "rs_btc": btc,
            "rs_market": market,
        },
        columns=OUTPUT_COLUMNS,
    )
