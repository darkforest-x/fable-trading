"""Synthetic contract checks for the native M3-A timed-fill diagnostic."""

import importlib.util
import unittest

import numpy as np
import pandas as pd

if importlib.util.find_spec("nautilus_trader") is None:
    raise unittest.SkipTest(
        "Run with ~/.local/bin/nautilus-python, not the training venv"
    )

from yoyo.layers.l3_backtest.nautilus_independent import ExitPolicy, run_native
from yoyo.research_workspace.m3_turnover_fills import HOUR_MS, execute

T0 = 1_800_000_000_000
BAR_COUNT = 51


def make_bars(*, gap_at=None):
    timestamps = [T0 + i * HOUR_MS for i in range(BAR_COUNT) if i != gap_at]
    closes = {T0 + i * HOUR_MS: 0.000000123 for i in range(BAR_COUNT)}
    closes[T0] = 0.000000123
    closes[T0 + 24 * HOUR_MS] = 0.000000124
    closes[T0 + 48 * HOUR_MS] = 0.000000120
    return pd.DataFrame(
        {
            "ts": timestamps,
            "open": [closes[t] for t in timestamps],
            "high": [closes[t] for t in timestamps],
            "low": [closes[t] for t in timestamps],
            "close": [closes[t] for t in timestamps],
        }
    )


def timed_policy():
    return ExitPolicy(
        opposite_hour_exit=False,
        round_trip_cost=0.0,
        fill_maker_fee=0.0005,
        fill_taker_fee=0.0005,
        pure_timed_exit=True,
    )


class M3TurnoverFillsTests(unittest.TestCase):
    def test_overlapping_positions_ignore_intrabar_excursions(self):
        b = make_bars()
        b.loc[7, ["high", "low"]] = [0.000000900, 0.000000001]
        r = execute("TEST-USDT-SWAP", b, [T0, T0 + HOUR_MS])
        self.assertEqual(len(r), 2)
        self.assertTrue((r.exit_ms - r.entry_ms == 24 * HOUR_MS).all())
        self.assertEqual(r.iloc[1].exit_price, b.close.iat[25])

    def test_small_prices_use_native_precision_and_charge_both_taker_fills(self):
        result = execute("EDEN-USDT-SWAP", make_bars(), [T0])
        row = result.iloc[0]
        self.assertEqual(row.entry_ms, T0 + HOUR_MS)
        self.assertEqual(row.exit_ms, T0 + 25 * HOUR_MS)
        self.assertAlmostEqual(row.entry_price, 0.000000123, places=15)
        self.assertAlmostEqual(row.exit_price, 0.000000124, places=15)
        expected_fee_bp = 5.0 * (1.0 + row.exit_price / row.entry_price)
        self.assertAlmostEqual(row.fee_bp, expected_fee_bp, places=6)
        self.assertAlmostEqual(row.net_bp, row.gross_bp - row.fee_bp, places=10)

    def test_duplicate_decisions_are_deduped_and_overlapping_exit_entry_share_close(
        self,
    ):
        result = execute(
            "EDEN-USDT-SWAP",
            make_bars(),
            [
                T0 + 24 * HOUR_MS,
                T0,
                T0,
                T0 + 24 * HOUR_MS,
            ],
        )
        self.assertEqual(result.decision_ms.tolist(), [T0, T0 + 24 * HOUR_MS])
        self.assertEqual(result.iloc[0].exit_ms, result.iloc[1].entry_ms)
        self.assertEqual(result.iloc[1].entry_ms, T0 + 25 * HOUR_MS)

    def test_missing_hour_inside_holding_path_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Incomplete 24h path"):
            execute("EDEN-USDT-SWAP", make_bars(gap_at=9), [T0])

    def test_future_bars_after_exit_cannot_change_outcomes(self):
        original = make_bars()
        changed = original.copy()
        later = changed.ts > T0 + 48 * HOUR_MS
        changed.loc[later, ["open", "high", "low", "close"]] = 0.000000999
        before = execute("EDEN-USDT-SWAP", original, [T0, T0 + 24 * HOUR_MS])
        after = execute("EDEN-USDT-SWAP", changed, [T0, T0 + 24 * HOUR_MS])
        pd.testing.assert_frame_equal(before, after)

    def test_pure_timed_native_mode_rejects_management_and_wrong_clock(self):
        with self.assertRaisesRegex(ValueError, "Pure timed exits cannot combine"):
            ExitPolicy(pure_timed_exit=True)

        frame = pd.DataFrame(
            [[1.0, 1.0, 1.0, 1.0], [1.0, 1.0, 1.0, 1.0]],
            columns=["open", "high", "low", "close"],
            index=pd.date_range("2026-01-01", periods=2, freq="60min", tz="UTC"),
        )
        entries = pd.DataFrame(
            [
                {
                    "trade_id": "invalid-clock",
                    "entry_i": 0,
                    "side": 1,
                    "entry": 1.0,
                    "stop": np.nan,
                    "risk": 1.0,
                    "end_i": 1,
                }
            ]
        )
        with self.assertRaisesRegex(ValueError, "require 60m"):
            run_native(
                frame,
                np.full(2, np.nan),
                np.zeros(2),
                entries,
                timed_policy(),
                tick=1e-9,
                symbol="TEST",
                execution_minutes=5,
            )

    def test_native_mode_refuses_a_real_stop_instead_of_silently_ignoring_it(self):
        frame = pd.DataFrame(
            [[1.0, 1.0, 1.0, 1.0], [1.0, 1.0, 1.0, 1.0]],
            columns=["open", "high", "low", "close"],
            index=pd.date_range("2026-01-01", periods=2, freq="60min", tz="UTC"),
        )
        entries = pd.DataFrame(
            [
                {
                    "trade_id": "has-stop",
                    "entry_i": 0,
                    "side": 1,
                    "entry": 1.0,
                    "stop": 0.5,
                    "risk": 0.5,
                    "end_i": 1,
                }
            ]
        )
        with self.assertRaisesRegex(ValueError, "NaN stops"):
            run_native(
                frame,
                np.full(2, np.nan),
                np.zeros(2),
                entries,
                timed_policy(),
                tick=1e-9,
                symbol="TEST",
                execution_minutes=60,
            )


if __name__ == "__main__":
    unittest.main()
