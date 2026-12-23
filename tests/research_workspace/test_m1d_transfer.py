"""Verify market independence and no silent loss of observations."""

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import m1d_transfer_data as d


def test_membership_is_the_whole_difference():
    cfg = d.config()
    original = d.m.prior("inputs")["periods"]["first"]["symbols"]
    assert not set(original) & set(cfg["symbols"])
    assert len(cfg["symbols"]) == 34 and len(original) == 26


def test_candle_binning_preserves_extremes_and_totals():
    raw = np.array(
        [
            [0, 10, 13, 8, 9, 1.2],
            [60000, 9, 16, 8, 11, 22.0],
            [120000, 11, 12, 6, 12, 1.1],
        ]
    )
    assert d.bin_bars(raw, 3)[0].tolist() == [0, 10, 16, 6, 12, 24.3]
    with pytest.raises(ValueError):
        d.bin_bars(raw, 2)


def test_zero_turnover_prefix_cannot_set_an_open_or_high():
    rows = np.array(
        [[0, 100, 100, 100, 100, 0], [60, 99, 99, 98, 98, 1], [120, 98, 98, 98, 98, 0]]
    )
    assert d.traded_bars(rows, 3).tolist() == [[0, 99, 99, 98, 98, 1]]
    rows[0, 1:5] = 98
    rows[1, 1:5] = 98
    rows[:, 5] = 0
    assert d.traded_bars(rows, 3).tolist() == [[0, 98, 98, 98, 98, 0]]


def test_cover_all_disputed_minutes_once():
    step = d.o.FIVE
    stamps = [12, 301, 305, 700, 900, 1001, 2001]
    pages = list(d.native_checks(0, 2100 * step, [v * step for v in stamps]))
    for point in stamps:
        assert sum(a <= point * step < b for a, b in pages) == 1
    assert all(0 < b - a <= 300 * step for a, b in pages)


def test_both_native_price_decisions_preserve_micro_grid():
    from yoyo.research_workspace.spike_goal import m1d_transfer as ux

    for original in (ux.r.cap.period, ux.m.rule.parent.upper.quote.lb.executable):
        f = ux.precision(original)
        assert (
            "SHIB-USDT-SWAP" in f.__code__.co_consts
            and "SHIB-USDT-SWAP" not in original.__code__.co_consts
        )
        assert f.__kwdefaults__ == original.__kwdefaults__
        assert f.__code__.co_code == original.__code__.co_code
