"""Execute frozen position brackets through NautilusTrader 1.231.0.

The source is ``nautilus_independent.run_native`` in this repository. Each
direction uses a monotone path that encounters its stop before its target when
both barriers are inside one candle: OLHC for longs and OHLC for shorts. The
adapter owns matching and receipts; OKX Lv1 fees are charged per actual fill,
while the configured 5 bp market slippage is reported afterward and never
changes which order the native engine fills.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd


MAKER_FEE = 0.0002
TAKER_FEE = 0.0005
MARKET_SLIPPAGE = 0.0005
BAR_INTERVAL = pd.Timedelta(minutes=5)
REQUIRED_JOBS = ("trade_id", "entry_i", "side", "stop", "target_price", "end_i")
OUTPUT_COLUMNS = (
    "trade_id", "entry_i", "exit_i", "entry", "exit_price", "gross", "fee", "slip",
    "reason", "entry_time", "exit_time", "path", "entry_fee_type", "exit_fee_type",
    "entry_commission", "exit_commission", "entry_fill_quantity", "exit_fill_quantity",
    "native_reason", "native_gross_r", "native_fee_r", "native_ambiguous", "double_touch",
    "native_position_id", "entry_fill", "exit_fill",
)


def _integer_column(values: pd.Series, name: str) -> None:
    for value in values:
        if isinstance(value, (bool, np.bool_)) or not isinstance(value, (int, np.integer)):
            raise ValueError(f"{name} must contain integers")


def precision(symbol: str) -> int:
    """Return the price precision agreed for the upstream OHLC and brackets."""
    if not isinstance(symbol, str) or not symbol:
        raise ValueError("symbol must be a nonempty string")
    base = symbol.split("-", 1)[0].upper()
    return {"BTC": 5, "ETH": 6, "BNB": 7}.get(base, 8)


def _validate_inputs(symbol: str, frame: pd.DataFrame, jobs: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, float]:
    if not isinstance(frame, pd.DataFrame) or not isinstance(jobs, pd.DataFrame):
        raise TypeError("frame and jobs must be pandas DataFrames")
    if not isinstance(frame.index, pd.DatetimeIndex) or frame.index.tz is None:
        raise ValueError("frame needs a timezone-aware UTC DatetimeIndex")
    if str(frame.index.tz) != "UTC":
        raise ValueError("frame index must use UTC")
    frame = frame.copy()
    frame.index = frame.index.as_unit("ns")
    if frame.empty or not frame.index.is_monotonic_increasing or frame.index.has_duplicates:
        raise ValueError("frame must be nonempty, unique and chronological")
    if len(frame) > 1 and not np.all(np.diff(frame.index.asi8) == BAR_INTERVAL.value):
        raise ValueError("frame must be continuous 5-minute bars indexed by close time")
    ohlc = ("open", "high", "low", "close")
    missing_bars = set(ohlc).difference(frame.columns)
    if missing_bars:
        raise ValueError(f"frame is missing OHLC columns: {sorted(missing_bars)}")
    prices = frame.loc[:, ohlc].to_numpy(dtype=float)
    if not np.isfinite(prices).all() or (prices <= 0).any():
        raise ValueError("OHLC prices must be finite and positive")
    if ((prices[:, 2] > np.minimum(prices[:, 0], prices[:, 3])).any()
            or (prices[:, 1] < np.maximum(prices[:, 0], prices[:, 3])).any()):
        raise ValueError("OHLC high/low do not contain open and close")

    missing_jobs = set(REQUIRED_JOBS).difference(jobs.columns)
    if missing_jobs:
        raise ValueError(f"jobs is missing columns: {sorted(missing_jobs)}")
    work = jobs.loc[:, REQUIRED_JOBS].copy()
    if work.trade_id.duplicated().any():
        raise ValueError("trade_id must be unique")
    _integer_column(work.trade_id, "trade_id")
    _integer_column(work.entry_i, "entry_i")
    _integer_column(work.end_i, "end_i")
    if not work.side.isin((-1, 1)).all():
        raise ValueError("side must be 1 or -1")
    if len(work):
        invalid_bounds = (
            (work.entry_i < 0) | (work.entry_i >= len(frame))
            | (work.end_i < work.entry_i) | (work.end_i >= len(frame))
        )
        if invalid_bounds.any():
            raise ValueError("entry_i and end_i must identify bars inside frame")
        work["entry"] = frame.open.iloc[work.entry_i.to_numpy(dtype=int)].to_numpy(dtype=float)
        work["risk"] = work.side.to_numpy(dtype=int) * (
            work.entry.to_numpy(dtype=float) - work.stop.to_numpy(dtype=float)
        )
        numeric = work[["stop", "target_price", "entry", "risk"]].to_numpy(dtype=float)
        if not np.isfinite(numeric).all() or (work[["stop", "target_price"]].to_numpy(dtype=float) <= 0).any():
            raise ValueError("stop and target_price must be finite positive prices")
        if (work.risk <= 0).any() or (work.side * (work.target_price - work.entry) <= 0).any():
            raise ValueError("stop and target must lie on their specified sides of entry")
    else:
        work["entry"] = pd.Series(dtype=float)
        work["risk"] = pd.Series(dtype=float)

    base = symbol.split("-", 1)[0] if isinstance(symbol, str) else ""
    if not base or ("-" in base):
        raise ValueError("symbol must begin with the OKX base asset, such as ETH-USDT-SWAP")
    if isinstance(symbol, str) and "-" in symbol and not symbol.endswith("-USDT-SWAP"):
        raise ValueError("symbol must be a USDT perpetual such as ETH-USDT-SWAP")

    # Keep native price-grid magnitudes within Nautilus 1.231.0's float-based
    # OHLC alignment check. The upstream OHLC and barriers share this precision.
    tick = 10.0 ** -precision(symbol)
    return frame, work, tick


def _fill_record(row: pd.Series | dict) -> dict:
    return dict(row)


def execute(symbol: str, frame: pd.DataFrame, jobs: pd.DataFrame) -> pd.DataFrame:
    """Return one native fill and cost record for every input ``trade_id``.

    Entries fill at ``frame.open[entry_i]``. Stops and targets remain native
    orders for the rest of the entry bar and following bars through ``end_i``;
    survivors exit at that bar's close. ``gross``, ``fee`` and ``slip`` are
    fractions of the actual initial entry notional. Funding is left to caller.
    """
    frame, work, tick = _validate_inputs(symbol, frame, jobs)
    if work.empty:
        return pd.DataFrame(columns=OUTPUT_COLUMNS)

    # Import the production adapter lazily so data preparation and validation
    # stay importable in environments that do not install NautilusTrader.
    from yoyo.layers.l3_backtest.nautilus_independent import ExitPolicy, run_native

    native_by_id: dict[int, dict] = {}
    fills_by_id: dict[int, list[dict]] = {}
    paths = {1: "OLHC", -1: "OHLC"}
    for side in (1, -1):
        side_jobs = work[work.side == side].copy()
        if side_jobs.empty:
            continue
        policy = ExitPolicy(
            opposite_hour_exit=False,
            round_trip_cost=0.0,
            target_from_entry=True,
            intrabar_path=paths[side],
            monotone_segments=True,
            fill_maker_fee=MAKER_FEE,
            fill_taker_fee=TAKER_FEE,
        )
        # Nautilus 1.231.0 PositionId accepts text, while the public API keeps
        # integer trade IDs. Preserve the integer outside the adapter boundary.
        side_jobs["trade_id"] = side_jobs.trade_id.map(str)
        native_rows, native_fills, _ = run_native(
            frame,
            np.full(len(frame), np.nan),
            np.zeros(len(frame)),
            side_jobs[["trade_id", "entry_i", "side", "entry", "stop", "risk", "target_price", "end_i"]],
            policy,
            tick=tick,
            market_tick=tick,
            symbol=symbol.split("-", 1)[0],
            execution_minutes=5,
            entry_order_mode="market_open",
        )
        if len(native_rows) != len(side_jobs) or native_rows.trade_id.duplicated().any():
            raise RuntimeError("native adapter did not return exactly one closed position per trade")
        for native_row in native_rows.to_dict("records"):
            key = int(native_row["trade_id"])
            native_by_id[key] = native_row
        if len(native_fills):
            for fill in native_fills.to_dict("records"):
                fills_by_id.setdefault(int(fill["trade_id"]), []).append(fill)

    result = []
    for job in work.to_dict("records"):
        trade_id = int(job["trade_id"])
        if trade_id not in native_by_id:
            raise RuntimeError(f"native adapter omitted trade_id {trade_id}")
        native = native_by_id[trade_id]
        trade_fills = fills_by_id.get(trade_id, [])
        entries = [fill for fill in trade_fills if fill["phase"] == "entry"]
        exits = [fill for fill in trade_fills if fill["phase"] != "entry"]
        if len(entries) != 1 or len(exits) != 1:
            raise RuntimeError(f"trade_id {trade_id} did not produce exactly one entry and one exit fill")
        entry_fill, exit_fill = entries[0], exits[0]
        quantity = float(entry_fill["quantity"])
        if quantity <= 0 or not math.isclose(quantity, float(exit_fill["quantity"]), rel_tol=0, abs_tol=1e-9):
            raise RuntimeError(f"trade_id {trade_id} has an incomplete native exit fill")
        entry = float(entry_fill["price"])
        exit_price = float(exit_fill["price"])
        if not math.isclose(entry, float(job["entry"]), rel_tol=0, abs_tol=max(tick * 1e-7, 2 * math.ulp(entry))):
            raise RuntimeError(f"trade_id {trade_id} did not enter at the requested bar open")
        if not math.isclose(exit_price, float(native["exit_price"]), rel_tol=0, abs_tol=max(tick * 1e-7, 2 * math.ulp(entry))):
            raise RuntimeError(f"trade_id {trade_id} native exit receipt does not reconcile")

        reason_code = int(native["reason"])
        reason = {1: "stop", 4: "target", 0: "timeout"}.get(reason_code)
        if reason is None:
            raise RuntimeError(f"unexpected native exit reason {reason_code} for trade_id {trade_id}")
        expected_exit_phase = {"stop": "stop", "target": "target", "timeout": "0"}[reason]
        if exit_fill["phase"] != expected_exit_phase:
            raise RuntimeError(f"native exit receipt phase differs for trade_id {trade_id}")
        entry_commission = float(entry_fill["commission"])
        exit_commission = float(exit_fill["commission"])
        initial_notional = entry * quantity
        fee = (entry_commission + exit_commission) / initial_notional
        gross = int(job["side"]) * (exit_price - entry) / entry
        exit_fee_type = "maker" if reason == "target" else "taker"
        expected_entry_commission = entry * quantity * TAKER_FEE
        expected_exit_commission = exit_price * quantity * (MAKER_FEE if exit_fee_type == "maker" else TAKER_FEE)
        # Nautilus Money rounds each commission independently to 8 USDT decimals.
        if (not math.isclose(entry_commission, expected_entry_commission, rel_tol=0, abs_tol=5.01e-9)
                or not math.isclose(exit_commission, expected_exit_commission, rel_tol=0, abs_tol=5.01e-9)):
            raise RuntimeError(f"native commission does not match the fill classes for trade_id {trade_id}")
        slip = MARKET_SLIPPAGE * (
            entry * quantity + (0.0 if exit_fee_type == "maker" else exit_price * quantity)
        ) / initial_notional
        native_fee = float(native["framework_commission"]) / initial_notional
        native_gross = float(native["gross_r"]) * float(job["risk"]) / entry
        if not math.isclose(fee, native_fee, rel_tol=1e-10, abs_tol=1e-12):
            raise RuntimeError(f"actual commissions do not reconcile for trade_id {trade_id}")
        if not math.isclose(gross, native_gross, rel_tol=1e-10, abs_tol=1e-12):
            raise RuntimeError(f"native gross return does not reconcile for trade_id {trade_id}")

        result.append({
            "trade_id": trade_id,
            "entry_i": int(job["entry_i"]),
            "exit_i": int(native["exit_i"]),
            "entry": entry,
            "exit_price": exit_price,
            "gross": gross,
            "fee": fee,
            "slip": slip,
            "reason": reason,
            "entry_time": str(native["entry_time"]),
            "exit_time": str(native["exit_time"]),
            "path": paths[int(job["side"])],
            "entry_fee_type": "taker",
            "exit_fee_type": exit_fee_type,
            "entry_commission": entry_commission,
            "exit_commission": exit_commission,
            "entry_fill_quantity": quantity,
            "exit_fill_quantity": float(exit_fill["quantity"]),
            "native_reason": reason_code,
            "native_gross_r": float(native["gross_r"]),
            "native_fee_r": float(native["fee_r"]),
            "native_ambiguous": bool(native["ambiguous"]),
            "double_touch": bool(native["ambiguous"]),
            "native_position_id": str(native["framework_position_id"]),
            "entry_fill": _fill_record(entry_fill),
            "exit_fill": _fill_record(exit_fill),
        })
    return pd.DataFrame(result, columns=OUTPUT_COLUMNS)
