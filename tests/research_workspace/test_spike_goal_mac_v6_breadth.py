import json
import subprocess

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_breadth as study


STEP = 300_000
N = 289


def path(start=100.0, end=100.0, leading_missing=0):
    values = np.full(N, start, dtype=float)
    values[-1] = end
    if leading_missing:
        values[:leading_missing] = np.nan
    return values


def inspect(prices, symbol="ETH-USDT-SWAP", side=1, payer=True, times=None, quote=None):
    if times is None:
        times = np.arange(N, dtype=np.int64) * STEP
    if quote is None:
        quote = int(times[-1] + STEP)
    return study.inspect(times, prices, quote, symbol, side, payer)


def test_peer_direction_counts_exclude_target_and_ties_pass():
    rows = {
        "ETH-USDT-SWAP": path(100.0, 1.0),
        "A-DOWN": path(110.0, 100.0),
        "B-FLAT": path(100.0, 100.0),
        "C-UP": path(100.0, 110.0),
        "Z-EMPTY": np.full(N, np.nan),
        "A-EMPTY": np.full(N, np.nan),
        "E-LISTED-LATE": path(100.0, 100.0, leading_missing=17),
    }

    result = inspect(rows)

    assert result["up"] == 1
    assert result["down"] == 1
    assert result["flat"] == 1
    assert result["missing"] == ["A-EMPTY", "E-LISTED-LATE", "Z-EMPTY"]
    # The target's large fall is excluded: peers have one up and one down vote.
    assert result["opposite"] is False
    assert result["drop"] is False


def test_strict_opposing_majority_only_drops_payer_and_respects_side():
    rows = {
        "ETH-USDT-SWAP": path(100.0, 105.0),
        "A-DOWN": path(110.0, 100.0),
        "B-DOWN": path(120.0, 100.0),
        "C-UP": path(100.0, 110.0),
    }

    long_paid = inspect(rows, side=1, payer=True)
    long_unpaid = inspect(rows, side=1, payer=False)
    short_paid = inspect(rows, side=-1, payer=True)

    assert (long_paid["up"], long_paid["down"], long_paid["flat"]) == (1, 2, 0)
    assert long_paid["opposite"] is True
    assert long_paid["drop"] is True
    assert long_unpaid["opposite"] is True
    assert long_unpaid["drop"] is False
    assert short_paid["opposite"] is False
    assert short_paid["drop"] is False


def test_no_peers_passes_and_confirmation_is_exactly_before_quote():
    times = np.arange(N, dtype=np.int64) * STEP
    rows = {"ETH-USDT-SWAP": path(100.0, 101.0)}

    result = inspect(rows, times=times, quote=int(times[-1] + STEP))

    assert (result["up"], result["down"], result["flat"]) == (0, 0, 0)
    assert result["missing"] == []
    assert result["opposite"] is False
    assert result["drop"] is False
    assert result["signal"] == int(times[-1])
    assert result["quote"] == int(times[-1] + STEP)


def test_rejects_a_quote_bar_or_misaligned_times():
    times = np.arange(N, dtype=np.int64) * STEP
    prices = {"ETH-USDT-SWAP": path()}

    with pytest.raises(ValueError):
        inspect(prices, times=times, quote=int(times[-1]))

    with pytest.raises(ValueError):
        inspect(prices, times=times, quote=int(times[-1] + STEP + 1))

    # A close at quote time would be a 290th, future observation.
    future_times = np.arange(N + 1, dtype=np.int64) * STEP
    future_prices = {"ETH-USDT-SWAP": np.ones(N + 1, dtype=float)}
    with pytest.raises(ValueError):
        inspect(future_prices, times=future_times, quote=int(future_times[-1] + STEP))

    broken_times = times.copy()
    broken_times[100] += 1
    with pytest.raises(ValueError):
        inspect(prices, times=broken_times, quote=int(times[-1] + STEP))


@pytest.mark.parametrize("kind", ["inside_nan", "tail_nan", "zero", "negative", "positive_inf", "negative_inf"])
def test_rejects_invalid_peer_history(kind):
    values = path(100.0, 101.0)
    if kind == "inside_nan":
        values[100] = np.nan
    elif kind == "tail_nan":
        values[-1] = np.nan
    elif kind == "zero":
        values[50] = 0.0
    elif kind == "negative":
        values[-1] = -1.0
    elif kind == "positive_inf":
        values[50] = np.inf
    else:
        values[50] = -np.inf

    with pytest.raises(ValueError):
        inspect({"ETH-USDT-SWAP": path(), "A-PEER": values})


def test_rejects_unheated_target_invalid_direction_and_non_bool_payer():
    blank = np.full(N, np.nan)
    late = path(100.0, 101.0, leading_missing=23)
    valid = path()

    with pytest.raises(ValueError):
        inspect({"ETH-USDT-SWAP": blank, "A-PEER": valid})
    with pytest.raises(ValueError):
        inspect({"ETH-USDT-SWAP": late, "A-PEER": valid})
    with pytest.raises(ValueError):
        inspect({"ETH-USDT-SWAP": valid}, side=0)
    with pytest.raises(ValueError):
        inspect({"ETH-USDT-SWAP": valid}, payer=np.bool_(True))


def test_observation_ignores_quote_and_future_on_each_clock():
    grid = np.arange(N + 2, dtype=np.int64) * STEP
    series = {"ETH": np.ones(N + 2), "OTHER": np.arange(N + 2, 0, -1, dtype=float)}
    row = dict(i=N, time=int(grid[N]), symbol="ETH", side=1, payer=True)
    before = study.observation(grid, series, row)
    assert before["drop"] and before["endpoints"]["OTHER"] == [291, 3]
    series["OTHER"][N:] = 999
    assert study.observation(grid, series, row) == before
    assert not study.observation(grid, series, dict(row, i=N + 1, time=int(grid[N+1])))["drop"]
    for bad in (dict(row, i=N - 1), dict(row, time=0), dict(row, i=N + 2)):
        with pytest.raises(ValueError):
            study.observation(grid, series, bad)


def test_overlap_checks_price_observation_not_window_local_payment():
    before = inspect({"ETH-USDT-SWAP": path(), "OTHER": path(100, 90)})
    later = dict(before, payer=False, drop=False)
    periods = {"first": {"all": {"proof": {"k": before}}}, "second": {"all": {"proof": {"k": later}}}}
    assert study.check_overlap(periods) == {"all": 1}
    later["endpoints"] = dict(before["endpoints"], OTHER=[101.0, 90.0])
    with pytest.raises(AssertionError):
        study.check_overlap(periods)


def test_swift_drop_flags_match_python_for_independent_synthetic_cases(tmp_path):
    cases = [
        inspect({"ETH-USDT-SWAP": path(), "A-UP": path(100.0, 110.0), "B-DOWN": path(110.0, 100.0)}),
        inspect({"ETH-USDT-SWAP": path(), "A-DOWN": path(110.0, 100.0), "B-DOWN": path(120.0, 100.0),
                 "C-UP": path(100.0, 110.0)}),
        inspect({"ETH-USDT-SWAP": path(), "A-DOWN": path(110.0, 100.0), "B-DOWN": path(120.0, 100.0),
                 "C-UP": path(100.0, 110.0)}, payer=False),
        inspect({"ETH-USDT-SWAP": path(), "A-DOWN": path(110.0, 100.0), "B-DOWN": path(120.0, 100.0),
                 "C-UP": path(100.0, 110.0)}, side=-1),
        inspect({"ETH-USDT-SWAP": path(), "A-EMPTY": np.full(N, np.nan)}),
    ]
    expected = [False, True, False, False, False]
    assert [row["drop"] for row in cases] == expected

    executable = tmp_path / "breadth-check"
    subprocess.run(["swiftc", "-parse-as-library", str(study.RULE), "-o", str(executable)], check=True)
    actual = json.loads(subprocess.check_output([executable], input=json.dumps(cases, allow_nan=False).encode()))
    assert actual == expected
