"""Tests for bridging forward paper fills into /api/strategy-backtest & /candles."""
from __future__ import annotations

import csv
import gzip
import json
import sqlite3
from pathlib import Path

import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from yoyo.monitor import strategy_backtest as api
from yoyo.monitor import strategy_paper_bridge as bridge


def _seed_reclaim_db(runtime: Path):
    db_path = runtime / "monday-reclaim-paper.sqlite3"
    con = sqlite3.connect(db_path)
    con.executescript("""
        CREATE TABLE signals (
            id INTEGER PRIMARY KEY, score REAL, ema_order INTEGER, score_basis TEXT
        );
        CREATE TABLE live_scores (
            signal_id INTEGER PRIMARY KEY, score REAL, status TEXT
        );
        CREATE TABLE positions (
            id INTEGER PRIMARY KEY, signal_id INTEGER, track INTEGER, symbol TEXT,
            side INTEGER, entry REAL, target REAL, backstop REAL, be_price REAL,
            fill_ms INTEGER, stage TEXT, taken INTEGER, notional REAL,
            remaining_notional REAL, exit_ms INTEGER, exit_price REAL, reason TEXT,
            net_bp REAL, pnl REAL, realized_pnl REAL, parent_id INTEGER
        );
        CREATE TABLE exits (
            id INTEGER PRIMARY KEY, position_id INTEGER, exit_ms INTEGER,
            exit_price REAL, notional REAL, reason TEXT
        );
    """)
    con.execute("INSERT INTO signals VALUES (1, 0.72, 4, 'touch_close')")
    con.execute("INSERT INTO signals VALUES (2, 0.81, 3, 'touch_close')")
    con.execute("INSERT INTO signals VALUES (3, 0.40, 1, 'touch_close')")
    con.execute("INSERT INTO live_scores VALUES (1, 0.74, 'ok')")
    con.execute("INSERT INTO live_scores VALUES (2, 0.83, 'ok')")
    # 1) Funded closed trade on allin3 (track 5060)
    con.execute("""
        INSERT INTO positions VALUES
        (101, 1, 5060, 'WCT-USDT-SWAP', -1, 0.031, 0.0276, 0.0403, 0.0309,
         1795896300000, 'closed', 1, 3000.0, 0.0, 1795897920000, 0.0276, 'target',
         1080.0, 324.0, 324.0, NULL)
    """)
    # 2) Funded OPEN trade on allin3 (track 5060)
    con.execute("""
        INSERT INTO positions VALUES
        (102, 2, 5060, 'PARTI-USDT-SWAP', -1, 0.0413, 0.0365, 0.0537, NULL,
         1795950000000, 'pending_confirm', 1, 2000.0, 2000.0, NULL, NULL, NULL,
         NULL, NULL, 0.0, NULL)
    """)
    # 3) Shadow (unfunded) row — must NEVER appear in backtest replay list
    con.execute("""
        INSERT INTO positions VALUES
        (103, 3, 5060, 'SHADOW-USDT-SWAP', 1, 1.0, 1.1, 0.7, NULL,
         1795960000000, 'closed', 0, 0.0, 0.0, 1795961000000, 1.05, 'target',
         500.0, 0.0, 0.0, NULL)
    """)
    con.commit()
    con.close()


def _seed_cloud_db(runtime: Path):
    db_path = runtime / "live-cloud-v17-paper.sqlite3"
    con = sqlite3.connect(db_path)
    con.executescript("""
        CREATE TABLE positions (
            position_id INTEGER PRIMARY KEY, event_id TEXT, symbol TEXT, side INTEGER,
            confirmed_ms INTEGER, entry_ms INTEGER, entry_price REAL, stop_price REAL,
            initial_notional_usdt REAL, initial_qty REAL, remaining_qty REAL,
            realized_pnl REAL, last_mark REAL, last_mark_ms INTEGER,
            status TEXT, exit_ms INTEGER, exit_price REAL, exit_reason TEXT
        );
        CREATE TABLE fills (
            fill_id INTEGER PRIMARY KEY, position_id INTEGER, time_ms INTEGER,
            phase TEXT, kind TEXT, qty REAL, price REAL
        );
    """)
    con.execute("""
        INSERT INTO positions VALUES
        (26, 'evt:pippin:1', 'PIPPIN-USDT-SWAP', 1, 1795953600000, 1795954127100,
         0.01563, 0.01503, 159.82, 10225.0, 10225.0, -0.08, 0.01650, 1796014800000,
         'open', NULL, NULL, NULL)
    """)
    con.execute("""
        INSERT INTO positions VALUES
        (23, 'evt:kite:1', 'KITE-USDT-SWAP', 1, 1795608000000, 1795651727934,
         0.1427, 0.1284, 146.77, 1028.5, 0.0, -14.79, 0.127, 1796007600000,
         'closed', 1796007600000, 0.12845, 'stop')
    """)
    con.execute("""
        INSERT INTO fills VALUES (1, 23, 1796007600000, 'intrabar', 'stop', 1028.5, 0.12845)
    """)
    con.commit()
    con.close()


@pytest.fixture
def saved_env(tmp_path):
    directory = tmp_path / "ledger"
    directory.mkdir()
    stamp = 1704186000000
    rows = [dict(time_ms=stamp, equity=1000, pnl=0, cashflow=1000, notional=0, side="",
                 entry_ms="", symbol="", trade_id="")]
    for symbol, pnl, delay in [("AAAUSDT", -5, 0), ("ETHUSDT", 30, 600000)]:
        rows.append(dict(time_ms=stamp + delay + 900000, equity=1000, pnl=pnl, cashflow=0,
                         notional=100, side=1, entry_ms=stamp + delay, symbol=symbol, trade_id=f"{symbol}:w:1"))
    with gzip.open(directory / "allin3-ledger.csv.gz", "wt") as f:
        w = csv.DictWriter(f, fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)
    meta = dict(track="allin3", start="2023-01-01", end="2024-01-03", funded=2, note="BE0", sources=["saved"])
    (directory / "manifest.json").write_text(json.dumps(dict(accounts={"allin3": meta}, source_commit="fixed")))

    runtime = tmp_path / "runtime"
    runtime.mkdir()
    _seed_reclaim_db(runtime)
    _seed_cloud_db(runtime)
    return directory, runtime


def test_include_paper_merges_funded_open_and_closed_without_polluting_backtest_meta(saved_env):
    directory, runtime = saved_env
    # Default: frozen backtest only (0 breaking changes)
    base = api.page("allin3", directory=directory)
    assert base["total"] == 2
    assert "paper_summary" not in base

    # With include_paper=True: 2 paper (open+closed, shadow excluded) + 2 backtest
    merged = api.page(
        "allin3",
        directory=directory,
        include_paper=True,
        runtime=runtime,
        quotes={"PARTI-USDT-SWAP": {"price": 0.039}},
    )
    assert merged["total"] == 4
    assert merged["meta"]["trades"] == 2  # frozen meta preserved intact
    assert merged["paper_summary"]["count"] == 2
    assert merged["paper_summary"]["open_count"] == 1
    assert merged["paper_summary"]["closed_count"] == 1
    assert merged["paper_summary"]["closed_pnl"] == pytest.approx(324.0)

    # Newest first: PARTI (open) -> WCT (closed paper) -> ETH (backtest) -> AAA (backtest)
    symbols = [r["symbol"] for r in merged["rows"]]
    assert symbols == ["PARTIUSDT", "WCTUSDT", "ETHUSDT", "AAAUSDT"]
    assert merged["rows"][0]["origin"] == "paper"
    assert merged["rows"][0]["status"] == "open"
    assert merged["rows"][0]["fills"]["exit_price"] is None
    assert merged["rows"][0]["pnl"] > 0  # live mark unrealized estimate
    assert merged["rows"][1]["origin"] == "paper"
    assert merged["rows"][1]["status"] == "closed"
    assert merged["rows"][1]["id"] == bridge.PAPER_ID_BASE + 101
    assert "SHADOWUSDT" not in symbols


def test_origin_filter_and_universal_query_search_across_tracks(saved_env):
    directory, runtime = saved_env
    only_paper = api.page("allin3", directory=directory, include_paper=True, origin="paper", runtime=runtime)
    assert [r["symbol"] for r in only_paper["rows"]] == ["PARTIUSDT", "WCTUSDT"]

    only_bt = api.page("allin3", directory=directory, include_paper=True, origin="backtest", runtime=runtime)
    assert [r["symbol"] for r in only_bt["rows"]] == ["ETHUSDT", "AAAUSDT"]

    # Query fuzzy search works on non-cloud tracks for both paper and backtest
    q_paper = api.page("allin3", directory=directory, include_paper=True, query="wct", runtime=runtime)
    assert [r["symbol"] for r in q_paper["rows"]] == ["WCTUSDT"]

    q_bt = api.page("allin3", directory=directory, include_paper=True, query="eth", runtime=runtime)
    assert [r["symbol"] for r in q_bt["rows"]] == ["ETHUSDT"]


def test_cloud_paper_rows_and_multiperiod_candles_endpoint(saved_env):
    _, runtime = saved_env
    rows = bridge.paper_rows("live-cloud-v17", runtime=runtime, now_ms=1796020000000)
    assert len(rows) == 2
    assert rows[0]["symbol"] == "PIPPINUSDT" and rows[0]["status"] == "open"
    assert rows[1]["symbol"] == "KITEUSDT" and rows[1]["status"] == "closed"
    assert len(rows[1]["fills"]["exit_legs"]) == 1

    class FakeClient:
        def clock(self):
            return 1796020000000

    class FakeCandles:
        client = FakeClient()

    class FakeChartHistory:
        candles = FakeCandles()
        calls = []

        def trade_window(self, symbol, period, entry_ms, exit_ms, *, require_weekly=True, allow_gaps=False):
            self.calls.append((symbol, period, require_weekly, allow_gaps))
            return {
                "bar": period,
                "timezone": "America/New_York",
                "candles": [{"time": 1795950000000, "open": 0.015, "high": 0.017, "low": 0.014, "close": 0.016, "volume": 100.0}],
                "weekly_ranges": [],
                "now_ms": 1796020000000,
                "last_close_ms": 1796020000000,
            }

    app = FastAPI()
    app.state.monday_chart_history = FakeChartHistory()
    api.install(app, runtime=runtime)
    client = TestClient(app)

    # Paper cloud trade allows finer periods like 1H without hitting frozen 12H 422 guard
    resp = client.get(
        "/api/strategy-backtest/candles",
        params={"track": "live-cloud-v17", "trade": bridge.PAPER_ID_BASE + 26, "period": "1H"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["origin"] == "paper"
    assert body["source"] == "OKX"
    assert body["bar"] == "1H"
    assert body["backtestTrade"]["symbol"] == "PIPPINUSDT"
    assert FakeChartHistory.calls[-1] == ("PIPPIN-USDT-SWAP", "1H", False, True)

    # Frozen cloud trade still requires 12H (backwards contract)
    frozen_resp = client.get(
        "/api/strategy-backtest/candles",
        params={"track": "live-cloud-v17", "trade": 171, "period": "1m"},
    )
    assert frozen_resp.status_code == 422
