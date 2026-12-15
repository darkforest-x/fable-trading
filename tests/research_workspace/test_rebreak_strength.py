"""Synthetic causal and universe checks for R2 relative strength."""

import numpy as np
import pandas as pd
import pytest

from yoyo.research_workspace.rebreak_strength import HOUR, strength_features


def write_shared(root, series, pools=None):
    """Write only synthetic shared inputs, with hourly opening timestamps."""
    (root / "data_1h").mkdir(exist_ok=True)
    pools = pools or {symbol: "main632" for symbol in series}
    pd.DataFrame(
        [{"symbol": symbol, "pool": pool} for symbol, pool in pools.items()]
    ).to_csv(root / "universe_manifest.csv", index=False)
    for symbol, (times, close) in series.items():
        np.savez(root / "data_1h" / f"{symbol}.npz", ts=times, close=close)


def series_with_return(change, hours=40):
    times = np.arange(hours, dtype=np.int64) * HOUR
    close = np.ones(hours, dtype=float)
    close[28] = 1.0 + change
    return times, close


def signals(*symbols, confirms=None):
    confirms = confirms if confirms is not None else [30 * HOUR] * len(symbols)
    return pd.DataFrame(
        {
            "group_id": [f"g{i}" for i in range(len(symbols))],
            "symbol": symbols,
            "confirm_close_ms": confirms,
        }
    )


def test_raw_prices_cutoff_and_no_future_leakage(tmp_path):
    times, close = series_with_return(0.2)
    close[4] = 1.123456789123
    close[28] = 1.234567891234
    data = {
        "AAA": (times.copy(), close.copy()),
        "BTCUSDT": series_with_return(0.05),
        "BBB": series_with_return(0.10),
    }
    write_shared(tmp_path, data)
    # A non-hour-aligned cutoff also uses only the last completed candle.
    s = signals("AAA", "AAA", confirms=[30 * HOUR, 30 * HOUR + HOUR // 2])
    before = strength_features(s, tmp_path)
    expected = close[28] / close[4] - 1
    np.testing.assert_allclose(before.rs_return, expected)
    np.testing.assert_allclose(before.vs_btc, expected - 0.05)
    np.testing.assert_allclose(before.rs_market, 0.075)
    np.testing.assert_allclose(before.vs_market, expected - 0.075)
    assert before.rs_breadth.tolist() == [2, 2]
    # The trigger candle and later closes must have no influence.
    for _, values in data.values():
        values[29:] = np.nan
    write_shared(tmp_path, data)
    pd.testing.assert_frame_equal(before, strength_features(s, tmp_path))


def test_excludes_target_and_btc_self_is_missing(tmp_path):
    data = {
        "AAA": series_with_return(0.8),
        "BTCUSDT": series_with_return(0.1),
        "BBB": series_with_return(0.2),
        "CCC": series_with_return(0.3),
    }
    # Other pools must never enter the benchmark, even if their files are absent.
    pools = {symbol: "main632" for symbol in data}
    pools["OUTSIDE"] = "delisted29"
    write_shared(tmp_path, data, pools)
    out = strength_features(signals("AAA", "BTCUSDT"), tmp_path)
    assert out.group_id.tolist() == ["g0", "g1"]
    assert out.rs_breadth.tolist() == [3, 3]
    assert out.loc[0, "rs_market"] == pytest.approx(0.2)
    assert out.loc[1, "rs_market"] == pytest.approx(0.3)
    assert out.loc[0, "vs_btc"] == pytest.approx(0.7)
    assert np.isnan(out.loc[1, "vs_btc"])


def test_gaps_and_invalid_prices_remove_entire_window(tmp_path):
    data = {
        "AAA": series_with_return(0.2),
        "BTCUSDT": series_with_return(0.1),
        "BBB": series_with_return(0.3),
        "CCC": series_with_return(0.4),
    }
    # Missing middle candle in AAA and a bad middle close in BBB.
    t, c = data["AAA"]
    data["AAA"] = (np.delete(t, 15), np.delete(c, 15))
    data["BBB"][1][15] = 0.0
    write_shared(tmp_path, data)
    out = strength_features(signals("AAA", "CCC"), tmp_path)
    assert np.isnan(out.loc[0, "rs_return"])
    assert np.isnan(out.loc[0, "vs_btc"])
    assert np.isnan(out.loc[0, "vs_market"])
    assert out.loc[0, "rs_breadth"] == 2
    assert out.loc[0, "rs_market"] == pytest.approx(0.25)
    assert out.loc[1, "rs_breadth"] == 1
    assert out.loc[1, "rs_market"] == pytest.approx(0.1)


def test_pool_is_point_in_time_and_window_must_exist(tmp_path):
    data = {
        "AAA": series_with_return(0.2),
        "BTCUSDT": series_with_return(0.1),
        "NEW": (np.arange(12, 40, dtype=np.int64) * HOUR, np.ones(28)),
        "OLD": (np.arange(0, 29, dtype=np.int64) * HOUR, np.ones(29)),
    }
    write_shared(tmp_path, data)
    out = strength_features(
        signals("AAA", "AAA", confirms=[30 * HOUR, 34 * HOUR]), tmp_path
    )
    # NEW has no 24-hour window at either time, OLD stops before the second.
    assert out.rs_breadth.tolist() == [2, 1]
    assert out.loc[0, "rs_market"] == pytest.approx(0.05)
    assert out.loc[1, "rs_market"] == pytest.approx(0.0)


def test_missing_btc_and_no_peers_are_missing(tmp_path):
    data = {
        "AAA": series_with_return(0.2),
        "BTCUSDT": series_with_return(0.1),
    }
    data["BTCUSDT"][1][10] = np.nan
    write_shared(tmp_path, data)
    out = strength_features(signals("AAA"), tmp_path)
    assert out.loc[0, "rs_breadth"] == 0
    assert np.isnan(out.loc[0, "rs_btc"])
    assert np.isnan(out.loc[0, "rs_market"])
    assert np.isnan(out.loc[0, "vs_btc"])
    assert np.isnan(out.loc[0, "vs_market"])


def test_missing_files_and_unknown_symbols_are_errors(tmp_path):
    data = {"BTCUSDT": series_with_return(0.1)}
    write_shared(tmp_path, data, {"BTCUSDT": "main632", "AAA": "main632"})
    with pytest.raises(FileNotFoundError):
        strength_features(signals("AAA"), tmp_path)
    with pytest.raises(ValueError, match="outside main632"):
        strength_features(signals("UNKNOWN"), tmp_path)
