from datetime import datetime, timezone

import pytest

from yoyo.research_workspace.spike_goal import mac_v6_contract_units as audit


def test_snapshot_must_precede_quote_day_and_may_not_skip_an_absence():
    symbol = "A-USDT-SWAP"
    stamp = int(datetime(2026, 9, 24, 16, 5, tzinfo=timezone.utc).timestamp()*1000)
    contract = dict(instId=symbol, state="live", instType="SWAP", ctType="linear",
                    settleCcy="USDT", ctValCcy="A", listTime=0, ctMult="1")
    tables = {"2026-09-24": {symbol: contract}}
    assert audit.terms(tables, symbol, stamp) == dict(state="no_prior_date")
    tables["2026-09-22"] = {symbol: contract}
    assert audit.terms(tables, symbol, stamp) == dict(state="conditional", snapshot="2026-09-22")
    tables["2026-09-23"] = {}
    assert audit.terms(tables, symbol, stamp)["state"] == "not_listed_in_snapshot"
    tables["2026-09-23"] = {symbol: dict(contract, ctValCcy="USDT")}
    assert audit.terms(tables, symbol, stamp)["state"] == "unsupported_terms"


def test_gross_quantity_exact_boundary_and_tick_conflict():
    bar = dict(open=.00966, high=.009694, low=.009654, close=.00969, vol=10)
    contract = dict(ctVal="10", tickSz="0.00001")
    check = audit.compare(bar, 100, 200, contract)
    assert check["tick_conflicts"] == ["high", "low"]
    assert not check["entry_excess"] and check["joint_excess"] and check["joint_ratio"] == 2
    assert audit.compare(bar, 100.001, 101, contract)["entry_excess"]
    with pytest.raises(ValueError):
        audit.compare(bar, 120, 100, contract)
    with pytest.raises(ValueError):
        audit.compare(dict(bar, vol=0), 10, 20, contract)


def test_hour_grid_and_decimal_volume_identity():
    grid = [(i*300000, 1, 3, 1, 2, .1) for i in range(12)]
    ref = (1, 3, 1, 2, 1.2)
    assert audit.hour(grid, ref, 0) == "agree"
    assert audit.hour(grid[:-1], ref, 0) == "incomplete"
    assert audit.hour([grid[0], *grid[:-1]], ref, 0) == "incomplete"
    assert audit.hour(grid, (*ref[:4], 1.200001), 0) == "volume_difference"
    assert audit.hour(grid, (1, 3, 1, 1, 1.2), 0) == "price_difference"
