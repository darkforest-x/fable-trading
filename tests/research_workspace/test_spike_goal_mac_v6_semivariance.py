import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_semivariance as study


STEP = 300_000
N = 289


def clock(start=1_800_000_000_000):
    times = start + np.arange(N, dtype=np.int64) * STEP
    return times, int(times[-1] + STEP)


def inspect(prices, side=1, payer=True, times=None, quote=None):
    if times is None:
        times, default_quote = clock()
        if quote is None:
            quote = default_quote
    elif quote is None:
        quote = int(times[-1] + STEP)
    return study.inspect(times, prices, quote, side, payer)


def test_semivariance_uses_log_returns_and_strict_tie_boundary():
    # Equal up and down log returns are a tie, so an opposing signal is not raised.
    tied = np.full(N, 100.0)
    tied[1:3] = (200.0, 100.0)
    result = inspect(tied, side=1)
    expected = np.log(2.0) ** 2

    assert result["favorable"] == pytest.approx(expected)
    assert result["adverse"] == pytest.approx(expected)
    assert result["opposite"] is False
    assert result["drop"] is False

    # A tiny additional downward log return crosses the boundary strictly.
    reversed_tie = tied.copy()
    reversed_tie[2] *= np.exp(-1e-6)
    result = inspect(reversed_tie, side=1)
    assert result["adverse"] > result["favorable"]
    assert result["opposite"] is True
    assert result["drop"] is True


def test_side_flips_favorable_and_adverse_and_virtual_is_never_dropped():
    prices = np.full(N, 100.0)
    prices[1] = 100.0 * np.exp(0.02)
    prices[2] = 100.0 * np.exp(0.01)

    long_result = inspect(prices, side=1, payer=True)
    short_result = inspect(prices, side=-1, payer=True)
    virtual_result = inspect(prices, side=-1, payer=False)

    assert long_result["favorable"] > long_result["adverse"]
    assert long_result["opposite"] is False
    assert long_result["drop"] is False
    assert short_result["favorable"] < short_result["adverse"]
    assert short_result["opposite"] is True
    assert short_result["drop"] is True
    assert virtual_result["opposite"] is True
    assert virtual_result["drop"] is False


def test_one_jump_can_outweigh_many_small_rises_despite_positive_total_move():
    returns = np.full(N - 1, 0.0003)
    returns[140] = -0.04
    prices = 100.0 * np.exp(np.r_[0.0, np.cumsum(returns)])
    result = inspect(prices, side=1, payer=True)

    log_returns = np.diff(np.log(prices))
    favorable = np.square(log_returns[log_returns > 0]).sum()
    adverse = np.square(log_returns[log_returns < 0]).sum()

    assert prices[-1] > prices[0]
    assert result["favorable"] == pytest.approx(favorable)
    assert result["adverse"] == pytest.approx(adverse)
    assert result["adverse"] > result["favorable"]
    assert result["opposite"] is True
    assert result["drop"] is True


def test_signal_and_quote_use_the_supplied_clock_and_exclude_quote_close():
    times_a, quote_a = clock(1_800_000_000_000)
    times_b, quote_b = clock(1_800_086_400_000)
    prices = np.full(N, 100.0)
    prices[-1] = 101.0

    result_a = inspect(prices, times=times_a, quote=quote_a)
    result_b = inspect(prices, times=times_b, quote=quote_b)

    assert result_a["signal"] == int(times_a[-1])
    assert result_a["quote"] == quote_a
    assert result_b["signal"] == int(times_b[-1])
    assert result_b["quote"] == quote_b
    assert quote_a - result_a["signal"] == STEP
    assert quote_b - result_b["signal"] == STEP


@pytest.mark.parametrize(
    "mutate",
    [
        lambda times, prices, quote: (times[:-1], prices, quote),
        lambda times, prices, quote: (times, prices[:-1], quote),
        lambda times, prices, quote: (times.reshape(N, 1), prices, quote),
        lambda times, prices, quote: (times, prices.reshape(N, 1), quote),
        lambda times, prices, quote: (times, prices, int(times[-1])),
        lambda times, prices, quote: (times, prices, quote + 1),
    ],
    ids=["short-times", "short-prices", "two-dimensional-times", "two-dimensional-prices",
         "close-at-quote", "misaligned-quote"],
)
def test_rejects_invalid_length_shape_and_quote_clock(mutate):
    times, quote = clock()
    prices = np.full(N, 100.0)
    bad_times, bad_prices, bad_quote = mutate(times, prices, quote)

    with pytest.raises(ValueError):
        study.inspect(bad_times, bad_prices, bad_quote, 1, True)


@pytest.mark.parametrize("bad_price", [0.0, -1.0, np.nan, np.inf, -np.inf])
def test_rejects_nonpositive_or_nonfinite_prices(bad_price):
    times, quote = clock()
    prices = np.full(N, 100.0)
    prices[127] = bad_price

    with pytest.raises(ValueError):
        study.inspect(times, prices, quote, 1, True)


def test_rejects_time_gap_and_illegal_direction():
    times, quote = clock()
    prices = np.full(N, 100.0)
    broken_times = times.copy()
    broken_times[127] += 1

    with pytest.raises(ValueError):
        study.inspect(broken_times, prices, quote, 1, True)
    with pytest.raises(ValueError):
        study.inspect(times, prices, quote, 0, True)
    with pytest.raises(ValueError):
        study.inspect(times, prices, quote, 2, True)
