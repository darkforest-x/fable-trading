"""M3-A independent 24-hour return diagnostics using Nautilus native fills.

This study measures one fixed-horizon long outcome per completed M3 decision.
The supplied bars are OKX USDT-swap 1h candles keyed by their opening time;
the entry and exit are market orders at the corresponding candle closes.
Execution semantics come from
``yoyo.layers.l3_backtest.nautilus_independent.run_native`` in NautilusTrader
1.231.0. Fees are charged on each native fill at the configured 5 bp taker
rate. The result excludes slippage and funding and does not represent a
capital-constrained portfolio.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

import numpy as np
import pandas as pd

HOUR_MS = 3_600_000
HOLD_HOURS = 24
ENTRY_DELAY_HOURS = 1
ROUND_TRIP_HOURS = ENTRY_DELAY_HOURS + HOLD_HOURS
TAKER_FEE = 0.0005
OUTPUT_COLUMNS = [
    "decision_ms",
    "entry_ms",
    "exit_ms",
    "entry_price",
    "exit_price",
    "gross_bp",
    "fee_bp",
    "net_bp",
]


def _integer_milliseconds(values, name: str) -> list[int]:
    result = []
    for value in values:
        if isinstance(value, (bool, np.bool_)) or not isinstance(
            value, (int, np.integer)
        ):
            raise TypeError(f"{name} must contain integer UTC milliseconds")
        result.append(int(value))
    return result


def _price_precision(values) -> int:
    places = 0
    for value in values:
        try:
            price = Decimal(str(value))
        except (InvalidOperation, ValueError):
            raise ValueError("OHLC prices must be finite positive decimals") from None
        if not price.is_finite() or price <= 0:
            raise ValueError("OHLC prices must be finite and positive")
        places = max(places, max(0, -price.normalize().as_tuple().exponent))
    if places > 12:
        raise ValueError("OHLC precision above 12 decimal places is unsupported")
    return places


def _base_currency(symbol: str) -> str:
    if not isinstance(symbol, str) or not re.fullmatch(r"[A-Z0-9]+-USDT-SWAP", symbol):
        raise ValueError(
            "symbol must be an uppercase OKX USDT swap, such as EDEN-USDT-SWAP"
        )
    return symbol.split("-", 1)[0]


def execute(symbol: str, bars: pd.DataFrame, decisions: list[int]) -> pd.DataFrame:
    """Return one native, fixed-24h long fill diagnostic per unique decision.

    ``bars.ts`` is a 1h candle opening time in integer milliseconds. A signal
    at ``decision_ms`` enters at the close of the bar opening at that time
    (``decision_ms + 1h``), then exits at the close of the bar opening 24h
    later (``decision_ms + 25h``). Every open timestamp from the entry bar
    through the exit bar must exist; incomplete paths raise instead of being
    silently dropped.
    """
    base = _base_currency(symbol)
    if not isinstance(bars, pd.DataFrame):
        raise TypeError("bars must be a pandas DataFrame")
    required = {"ts", "open", "high", "low", "close"}
    missing = required.difference(bars.columns)
    if missing:
        raise ValueError(f"bars are missing columns: {sorted(missing)}")
    if not isinstance(decisions, list):
        raise TypeError("decisions must be a list of integer UTC milliseconds")

    open_ms = _integer_milliseconds(bars["ts"].tolist(), "bars.ts")
    if not open_ms or open_ms != sorted(open_ms) or len(open_ms) != len(set(open_ms)):
        raise ValueError("bars must be nonempty, unique, and sorted by ts")
    if any(timestamp % HOUR_MS for timestamp in open_ms):
        raise ValueError("bars.ts values must be exact 1h opening timestamps")

    raw_prices = bars[["open", "high", "low", "close"]]
    precision = _price_precision(raw_prices.to_numpy(dtype=object).ravel())
    prices = raw_prices.apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float)
    if not np.isfinite(prices).all():
        raise ValueError("OHLC prices must be finite numeric values")
    opens, highs, lows, closes = prices.T
    if (
        (highs < np.maximum(opens, closes))
        | (lows > np.minimum(opens, closes))
        | (highs < lows)
    ).any():
        raise ValueError("OHLC values are inconsistent")

    decision_values = _integer_milliseconds(decisions, "decisions")
    if any(timestamp % HOUR_MS for timestamp in decision_values):
        raise ValueError("decisions must be exact hourly close timestamps")
    unique_decisions = sorted(set(decision_values))
    if not unique_decisions:
        return pd.DataFrame(columns=OUTPUT_COLUMNS)

    position_by_open = {timestamp: i for i, timestamp in enumerate(open_ms)}
    entry_indices, exit_indices = [], []
    for decision_ms in unique_decisions:
        expected = range(decision_ms, decision_ms + HOLD_HOURS * HOUR_MS + 1, HOUR_MS)
        missing_times = [
            timestamp for timestamp in expected if timestamp not in position_by_open
        ]
        if missing_times:
            raise ValueError(
                f"Incomplete 24h path for decision_ms={decision_ms}; "
                f"missing bar opens: {missing_times[:3]}"
            )
        entry_indices.append(position_by_open[decision_ms])
        exit_indices.append(position_by_open[decision_ms + HOLD_HOURS * HOUR_MS])

    from yoyo.layers.l3_backtest.nautilus_independent import ExitPolicy, run_native

    # run_native indexes completed bars by close time; OKX source bars are open-keyed.
    close_times = [timestamp + HOUR_MS for timestamp in open_ms]
    frame = pd.DataFrame(
        prices,
        columns=["open", "high", "low", "close"],
        index=pd.to_datetime(close_times, unit="ms", utc=True),
    )
    entry_prices = [float(closes[index]) for index in entry_indices]
    entries = pd.DataFrame(
        [
            {
                "trade_id": f"m3-a-{i}",
                "entry_i": entry_i,
                "side": 1,
                "entry": entry_prices[i],
                "stop": np.nan,
                "risk": entry_prices[i],
                "end_i": exit_indices[i],
                "decision_ms": decision_ms,
            }
            for i, (decision_ms, entry_i) in enumerate(
                zip(unique_decisions, entry_indices)
            )
        ]
    )
    policy = ExitPolicy(
        opposite_hour_exit=False,
        round_trip_cost=0.0,
        fill_maker_fee=0.0002,
        fill_taker_fee=TAKER_FEE,
        pure_timed_exit=True,
    )
    native_rows, fills, audit = run_native(
        frame,
        np.full(len(frame), np.nan),
        np.zeros(len(frame)),
        entries,
        policy,
        tick=10.0**-precision,
        market_tick=10.0**-precision,
        symbol=base,
        execution_minutes=60,
        entry_order_mode="market",
    )
    if audit["engine"] != "nautilus_trader" or audit["version"] != "1.231.0":
        raise RuntimeError("Unexpected native execution engine or version")

    expected_by_id = {row.trade_id: row for row in entries.itertuples()}
    native_by_id = {row.trade_id: row for row in native_rows.itertuples()}
    if set(native_by_id) != set(expected_by_id):
        raise RuntimeError(
            "Native time-only replay did not close every submitted trade"
        )

    output = []
    for i, decision_ms in enumerate(unique_decisions):
        trade_id = f"m3-a-{i}"
        row = native_by_id[trade_id]
        trade_fills = fills.loc[fills.trade_id == trade_id]
        entry_fill = trade_fills.loc[trade_fills.phase == "entry"]
        exit_fill = trade_fills.loc[trade_fills.phase == "0"]
        if (
            len(entry_fill) != 1
            or len(exit_fill) != 1
            or int(row.reason) != 0
            or int(row.entry_i) != entry_indices[i]
            or int(row.exit_i) != exit_indices[i]
        ):
            raise RuntimeError(
                f"Native fills violated the fixed close-time contract for {trade_id}"
            )
        entry_fill = entry_fill.iloc[0]
        exit_fill = exit_fill.iloc[0]
        entry_ms = int(entry_fill.ts_ns) // 1_000_000
        exit_ms = int(exit_fill.ts_ns) // 1_000_000
        expected_entry_ms = decision_ms + ENTRY_DELAY_HOURS * HOUR_MS
        expected_exit_ms = decision_ms + ROUND_TRIP_HOURS * HOUR_MS
        if entry_ms != expected_entry_ms or exit_ms != expected_exit_ms:
            raise RuntimeError(
                f"Native fill timestamps differ from the requested hourly clock for {trade_id}"
            )

        entry_price = Decimal(str(entry_fill.price))
        exit_price = Decimal(str(exit_fill.price))
        quantity = Decimal(str(entry_fill.quantity))
        if Decimal(str(exit_fill.quantity)) != quantity:
            raise RuntimeError(
                f"Native time-only trade was not fully closed for {trade_id}"
            )
        notional = entry_price * quantity
        commission = sum(
            (Decimal(str(value)) for value in trade_fills.commission), Decimal(0)
        )
        gross_bp = (exit_price / entry_price - Decimal(1)) * Decimal(10_000)
        fee_bp = commission / notional * Decimal(10_000)
        output.append(
            {
                "decision_ms": decision_ms,
                "entry_ms": entry_ms,
                "exit_ms": exit_ms,
                "entry_price": float(entry_price),
                "exit_price": float(exit_price),
                "gross_bp": float(gross_bp),
                "fee_bp": float(fee_bp),
                "net_bp": float(gross_bp - fee_bp),
            }
        )
    return pd.DataFrame(output, columns=OUTPUT_COLUMNS)
