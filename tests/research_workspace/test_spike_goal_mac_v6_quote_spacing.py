import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_quote_spacing as study


def test_distinct_prices_include_nonconsecutive_neighbors_and_exact_allowance():
    closes = [100.05, 130.] + [100.]*287
    assert study.spacing(closes) == dict(distinct=3, gap="0.05", keep=True)
    closes[0] = 100.05001
    assert not study.spacing(closes)["keep"]
    assert study.spacing([100.]*289) == dict(distinct=1, gap=None, keep=False)


def test_quote_price_sets_allowance_and_only_last_day_is_used():
    grid = np.arange(291)*study.m.o.FIVE
    prices = np.array([100.01, 100.06] + [100.]*288 + [100.01])
    row = dict(i=289, price=100.)
    result = study.observe(row, prices, grid)
    assert result["start"] == grid[1] and result["time"] == grid[289]
    assert not result["keep"]
    assert result == study.observe(row, prices[:290], grid[:290])
    prices[289] = 200.
    assert study.observe(dict(row, price=200.), prices, grid)["keep"]
    with pytest.raises(ValueError):
        study.observe(row, prices, grid)


def test_missing_history_does_not_silently_become_an_exclusion():
    grid = np.arange(289)*study.m.o.FIVE
    prices = np.ones(len(grid))
    with pytest.raises(ValueError):
        study.observe(dict(i=287, price=1.), prices, grid)
    row = dict(i=288, price=1.)
    prices[0] = np.nan
    with pytest.raises(ValueError):
        study.observe(row, prices, grid)
    prices[0] = 1.
    grid[0] += 1
    with pytest.raises(ValueError):
        study.observe(row, prices, grid)


def test_rejection_precedes_virtual_or_funded_reservation_and_preserves_order():
    grid = np.arange(290)*study.m.o.FIVE
    market = {s: (np.array([x]+[100.]*288+[100.001]), None)
              for s, x in zip("abcd", [101., 100.01, 101., 100.01])}
    rows = [dict(event=s, i=288, price=100., symbol=s, payer=s in "cd") for s in market]
    decisions, chosen = study.select(rows, market, grid)
    assert chosen == [rows[1], rows[3]]
    assert len(decisions) == 4
    assert [d["keep"] for d in decisions.values()] == [False, True, False, True]
