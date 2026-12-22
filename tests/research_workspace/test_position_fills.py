"""Synthetic native receipt checks for market-open fixed brackets."""

import numpy as np
import pandas as pd
import pytest

from yoyo.research_workspace.spike_goal.position_fills import execute


def bars(rows):
    index = pd.date_range("2024-01-01 00:05:00", periods=len(rows), freq="5min", tz="UTC")
    return pd.DataFrame(rows, index=index, columns=["open", "high", "low", "close"], dtype=float)


def run(frame, jobs, symbol="ETH-USDT-SWAP"):
    pytest.importorskip("nautilus_trader")
    return execute(symbol, frame, pd.DataFrame(jobs))


def bracket(trade_id, *, entry_i=0, side=1, stop=90, target=130, end_i=1):
    return dict(
        trade_id=trade_id,
        entry_i=entry_i,
        side=side,
        stop=float(stop),
        target_price=float(target),
        end_i=end_i,
    )


def test_direction_specific_paths_choose_stop_first_when_both_brackets_touch():
    frame = bars([[100, 135, 65, 100], [100, 101, 99, 100]])
    jobs = [
        bracket(11, side=1, stop=90, target=130, end_i=1),
        bracket(12, side=-1, stop=110, target=70, end_i=1),
    ]

    result = run(frame, jobs).set_index("trade_id")

    assert result.loc[11, "reason"] == "stop"
    assert result.loc[11, "exit_price"] == pytest.approx(90)
    assert result.loc[11, "path"] == "OLHC"
    assert result.loc[12, "reason"] == "stop"
    assert result.loc[12, "exit_price"] == pytest.approx(110)
    assert result.loc[12, "path"] == "OHLC"
    assert result["double_touch"].all()
    assert result.entry_fee_type.eq("taker").all()
    assert result.exit_fee_type.eq("taker").all()


@pytest.mark.parametrize(
    "side,stop,target,bar,path",
    [
        (1, 90, 130, [100, 131, 99, 125], "OLHC"),
        (-1, 110, 70, [100, 101, 69, 75], "OHLC"),
    ],
)
def test_three_r_target_is_native_limit_and_uses_maker_fee(side, stop, target, bar, path):
    frame = bars([[100, 101, 99, 100], bar, [bar[3], bar[3] + 1, bar[3] - 1, bar[3]]])
    result = run(frame, [bracket(21, side=side, stop=stop, target=target, end_i=2)]).iloc[0]

    assert result.reason == "target"
    assert result.exit_price == pytest.approx(target)
    assert side * (result.exit_price - result.entry) / abs(result.entry - stop) == pytest.approx(3.0)
    assert result.path == path
    assert result.entry_fee_type == "taker"
    assert result.exit_fee_type == "maker"
    assert result.entry_commission == pytest.approx(1000 * 0.0005)
    assert result.exit_commission == pytest.approx(1000 * (target / 100) * 0.0002)
    assert result.fee == pytest.approx(0.0005 + target / 100 * 0.0002)
    assert result.slip == pytest.approx(0.0005)
    assert result.exit_fill["phase"] == "target"
    assert bool(result.double_touch) is False


def test_timeout_is_market_taker_and_slippage_is_separate():
    frame = bars([[100, 101, 99, 100], [100, 108, 95, 104]])
    result = run(frame, [bracket(31, end_i=1)]).iloc[0]

    assert result.reason == "timeout"
    assert result.exit_i == 1
    assert pd.Timestamp(result.exit_time) == frame.index[1]
    assert result.exit_price == pytest.approx(104)
    assert result.entry_fee_type == result.exit_fee_type == "taker"
    assert result.exit_fill["phase"] == "0"
    assert result.fee == pytest.approx(0.0005 * (1 + 104 / 100))
    assert result.slip == pytest.approx(0.0005 * (1 + 104 / 100))


def test_overlapping_positions_and_same_open_entries_all_receive_independent_fills():
    frame = bars([
        [100, 101, 99, 100],
        [100, 115, 95, 105],
        [105, 131, 95, 120],
        [120, 125, 100, 110],
    ])
    jobs = [
        bracket(41, entry_i=0, side=1, stop=90, target=130, end_i=3),
        bracket(42, entry_i=0, side=1, stop=90, target=130, end_i=3),
        bracket(43, entry_i=0, side=-1, stop=110, target=70, end_i=3),
        bracket(44, entry_i=1, side=1, stop=90, target=135, end_i=3),
    ]

    result = run(frame, jobs).set_index("trade_id")

    assert set(result.index) == {41, 42, 43, 44}
    assert len(result) == len(jobs)
    assert result.loc[41, "reason"] == result.loc[42, "reason"] == "target"
    assert result.loc[43, "reason"] == "stop"
    assert result.loc[44, "reason"] == "timeout"
    assert result.loc[44, "exit_i"] == 3
    assert (result.entry_fill_quantity == result.exit_fill_quantity).all()
    assert result.native_position_id.nunique() == len(jobs)
    assert result.exit_fill.map(lambda receipt: receipt["trade_id"]).eq(
        result.index.astype(str)
    ).all()


def test_opening_gap_stop_uses_gap_price_and_open_time():
    frame = bars([[100, 101, 99, 100], [85, 89, 84, 88], [88, 90, 86, 89]])
    result = run(frame, [bracket(51, stop=90, target=130, end_i=2)]).iloc[0]

    assert result.reason == "stop"
    assert result.exit_price == pytest.approx(85)
    assert result.exit_fill["intrabar_phase"] == 0
    assert pd.Timestamp(result.exit_time) == frame.index[1] - pd.Timedelta(minutes=5)


def test_target_opening_gap_keeps_limit_price_and_maker_class():
    frame = bars([[100, 101, 99, 100], [135, 137, 134, 136], [136, 137, 135, 136]])
    result = run(frame, [bracket(61, stop=90, target=130, end_i=2)]).iloc[0]

    assert result.reason == "target"
    assert result.exit_price == pytest.approx(130)
    assert result.exit_fee_type == "maker"
    assert result.exit_fill["intrabar_phase"] == 0


@pytest.mark.parametrize(
    "symbol,entry,stop,target,high,low,first_high,first_low,trade_id",
    [
        ("ADA-USDT-SWAP", 0.30, 0.27, 0.39, 0.39, 0.30, 0.31, 0.29, 2**40 + 17),
        ("BTC-USDT-SWAP", 86000.0, 85900.0, 86300.0, 86300.0, 86000.0, 86050.0, 85950.0, 2**40 + 18),
    ],
)
def test_native_price_precision_handles_high_low_prices_and_large_trade_ids(
    symbol, entry, stop, target, high, low, first_high, first_low, trade_id
):
    frame = bars([[entry, first_high, first_low, entry], [entry, high, low, target]])
    result = run(
        frame,
        [bracket(trade_id, stop=stop, target=target, end_i=1)],
        symbol=symbol,
    ).iloc[0]

    assert result.trade_id == trade_id
    assert result.reason == "target"
    assert result.entry == pytest.approx(entry, abs=1e-9)
    assert result.exit_price == pytest.approx(target, abs=1e-9)
    assert result.exit_fee_type == "maker"
    assert result.entry_fill["trade_id"] == str(trade_id)
    assert result.exit_fill["trade_id"] == str(trade_id)


def test_rejects_noncontinuous_clock_and_bad_bracket_geometry():
    frame = bars([[100, 101, 99, 100], [100, 101, 99, 100], [100, 101, 99, 100]])
    gap = frame.drop(index=frame.index[1])
    job = [bracket(71, end_i=1)]
    with pytest.raises(ValueError, match="continuous 5-minute"):
        execute("ETH-USDT-SWAP", gap, pd.DataFrame(job))
    with pytest.raises(ValueError, match="stop and target"):
        execute("ETH-USDT-SWAP", frame, pd.DataFrame([bracket(72, stop=110, target=130, end_i=1)]))


def test_nonintegral_usdt_commission_uses_native_currency_rounding():
    data = bars([[.31115, .31117, .31, .311], [.311, .312, .308, .309]])
    trade = bracket(4, stop=.30813552, target=.32019344)
    row = run(data, [trade], symbol='ADA-USDT-SWAP').iloc[0]
    expected = row.exit_price * row.exit_fill_quantity * .0005
    assert 0 < abs(expected - row.exit_commission) <= 5.01e-9
