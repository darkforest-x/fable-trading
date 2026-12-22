from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, Mapping

from fastapi import FastAPI
from fastapi.testclient import TestClient

from yoyo.monitor.chart_periods import step_ms
from yoyo.monitor.full_history_store import (
    DEFAULT_TOP20,
    FullHistoryStore,
    STORED_PERIODS,
    aggregate_5m_candles,
    install,
)


def _make_fake_exchange(series_by_symbol: dict[str, dict[str, list[tuple[int, float, float, float, float, float]]]], list_times: dict[str, int]):
    """In-memory OKX `/api/v5/market/history-candles` + `/api/v5/public/instruments` mock."""
    calls: list[tuple[str, dict[str, str]]] = []
    bar_to_period = {
        "1Dutc": "1D",
        "12Hutc": "12H",
        "4H": "4H",
        "1H": "1H",
        "5m": "5m",
        "15m": "15m",
        "30m": "30m",
        "1m": "1m",
    }

    def http_get(path: str, params: Mapping[str, str]) -> list[Any]:
        calls.append((path, dict(params)))
        if path == "/api/v5/public/instruments":
            return [{"instId": k, "listTime": str(v)} for k, v in list_times.items()]
        if path == "/api/v5/market/history-candles":
            sym = str(params["instId"]).upper()
            bar = str(params["bar"])
            period = bar_to_period.get(bar, bar)
            after = int(params["after"])
            limit = int(params.get("limit", "300"))
            rows = series_by_symbol.get(sym, {}).get(period, [])
            # OKX returns descending timestamps strictly less than `after`
            older = [r for r in rows if r[0] < after]
            older.sort(key=lambda r: r[0], reverse=True)
            chunk = older[:limit]
            return [
                [str(t), str(o), str(h), str(l), str(c), str(v), "0", "0", "1"]
                for (t, o, h, l, c, v) in chunk
            ]
        return []

    return http_get, calls


def _gen_series(start_ms: int, count: int, period: str, base_price: float = 100.0):
    st = step_ms(period)
    out = []
    for i in range(count):
        t = start_ms + i * st
        o = base_price + i * 0.1
        c = o + 0.05
        out.append((t, o, max(o, c) + 0.2, min(o, c) - 0.2, c, 10.0 + i))
    return out


def test_aggregate_5m_candles_lossless_15m_and_30m():
    t0 = 1_700_006_400_000  # aligned to 30m (1_800_000 ms)
    assert t0 % 1_800_000 == 0
    rows = [
        (t0 + i * 300_000, 100.0 + i, 105.0 + i, 95.0 - i, 101.0 + i, 10.0)
        for i in range(6)
    ]
    agg15 = aggregate_5m_candles(rows, 3)
    assert len(agg15) == 2
    assert agg15[0] == {
        "time": t0,
        "open": 100.0,
        "high": 107.0,
        "low": 93.0,
        "close": 103.0,
        "volume": 30.0,
    }
    assert agg15[1]["time"] == t0 + 900_000
    assert agg15[1]["open"] == 103.0
    assert agg15[1]["close"] == 106.0
    assert agg15[1]["volume"] == 30.0

    agg30 = aggregate_5m_candles(rows, 6)
    assert len(agg30) == 1
    assert agg30[0] == {
        "time": t0,
        "open": 100.0,
        "high": 110.0,
        "low": 90.0,
        "close": 106.0,
        "volume": 60.0,
    }


def test_watchlist_top20_and_manual_priority_queue(tmp_path: Path):
    # Seed ordered watchlist in alert-rules.sqlite3 with 25 items
    ar_db = tmp_path / "alert-rules.sqlite3"
    with sqlite3.connect(ar_db) as conn:
        conn.execute("CREATE TABLE watchlist (symbol TEXT PRIMARY KEY, ord INTEGER NOT NULL)")
        syms = [f"COIN{i}-USDT-SWAP" for i in range(25)]
        conn.executemany("INSERT INTO watchlist(symbol, ord) VALUES (?, ?)", [(s, i) for i, s in enumerate(syms)])

    now_ms = 1_795_600_000_000
    store = FullHistoryStore(tmp_path, clock=lambda: now_ms, page_delay_sec=0.0, auto_top_n=20)
    registered = store.refresh_watchlist_top20()
    assert len(registered) == 20
    assert registered[0] == "COIN0-USDT-SWAP"
    assert "COIN20-USDT-SWAP" not in registered

    ov = store.overview()
    assert ov["total_count"] == 20
    assert ov["items"][0]["symbol"] == "COIN0-USDT-SWAP"
    assert ov["items"][0]["source"] == "watchlist_top20"

    # Manual request for a 21st+ symbol jumps directly to #1 priority
    req_st = store.request_download("COIN24-USDT-SWAP")
    assert req_st["status"] == "queued"
    assert req_st["source"] == "manual"
    ov2 = store.overview()
    assert ov2["items"][0]["symbol"] == "COIN24-USDT-SWAP"

    # Without alert-rules DB, falls back to DEFAULT_TOP20
    empty_dir = tmp_path / "empty_rt"
    store2 = FullHistoryStore(empty_dir, clock=lambda: now_ms, page_delay_sec=0.0, auto_top_n=20)
    assert store2.refresh_watchlist_top20() == list(DEFAULT_TOP20[:20])


def test_sync_symbol_backwards_to_genesis_and_local_window_reads(tmp_path: Path):
    # Anchor timestamps on clean 1D / 30m UTC boundary
    day_ms = 86_400_000
    genesis_ms = 1_700_006_400_000  # 2023-11-15T00:00:00Z
    now_ms = genesis_ms + 30 * day_ms

    series = {
        "BTC-USDT-SWAP": {
            "1D": _gen_series(genesis_ms, 28, "1D"),
            "12H": _gen_series(genesis_ms, 56, "12H"),
            "4H": _gen_series(genesis_ms, 168, "4H"),
            "1H": _gen_series(genesis_ms, 400, "1H"),
            "5m": _gen_series(genesis_ms, 720, "5m"),  # spans 3 pages (300 + 300 + 120)
        }
    }
    http_get, _ = _make_fake_exchange(series, {"BTC-USDT-SWAP": genesis_ms - 5 * day_ms})
    store = FullHistoryStore(tmp_path, http_get=http_get, clock=lambda: now_ms, page_delay_sec=0.0, auto_top_n=0)
    store.request_download("BTC-USDT-SWAP")

    st = store.sync_symbol("BTC-USDT-SWAP", max_pages_per_turn=50)
    assert st["status"] == "ready"
    assert st["progress_pct"] == 100.0
    assert st["earliest_ms"] == genesis_ms
    assert st["total_5m_bars"] == 720

    # Local 5m window around middle
    mid_ms = genesis_ms + 360 * 300_000
    win_5m = store.read_local_window("BTC-USDT-SWAP", "5m", around_ms=mid_ms, limit=100)
    assert win_5m is not None
    assert win_5m["source"] == "local_full_history"
    assert win_5m["backwards_complete"] is True
    assert len(win_5m["candles"]) == 100

    # Derived 15m from local 5m without extra storage
    win_15m = store.read_local_window("BTC-USDT-SWAP", "15m", around_ms=mid_ms, limit=40)
    assert win_15m is not None
    assert win_15m["source"] == "local_full_history"
    assert len(win_15m["candles"]) >= 30
    assert win_15m["candles"][0]["time"] % 900_000 == 0

    # Backward page before genesis returns empty with has_more_older == False
    before_genesis = store.read_local_window("BTC-USDT-SWAP", "5m", before_ms=genesis_ms, limit=100)
    assert before_genesis is not None
    assert before_genesis["candles"] == []
    assert before_genesis["has_more_older"] is False

    # Fast earliest lookup hits local DB with zero HTTP calls
    assert store.probe_earliest_ms("BTC-USDT-SWAP", "5m") == genesis_ms
    assert store.probe_earliest_ms("BTC-USDT-SWAP", "12H") == genesis_ms

    # Stale-before_ms guard: must return None if local store lags behind before_ms
    # (prevents tearing an internal candle gap between newest_stored and caller's earliest bar)
    newest_5m = genesis_ms + 719 * 300_000
    assert store.read_local_window("BTC-USDT-SWAP", "5m", before_ms=newest_5m + 300_000, limit=50) is not None
    assert store.read_local_window("BTC-USDT-SWAP", "5m", before_ms=newest_5m + 600_000, limit=50) is None
    # Derived 15m: last complete 15m bucket ends at newest_5m (720 = 240 * 3 complete 15m bars)
    next_15m = newest_5m + 300_000
    assert next_15m % 900_000 == 0
    ok_15m = store.read_local_window("BTC-USDT-SWAP", "15m", before_ms=next_15m, limit=20)
    assert ok_15m is not None and ok_15m["candles"][-1]["time"] == next_15m - 900_000
    assert store.read_local_window("BTC-USDT-SWAP", "15m", before_ms=next_15m + 900_000, limit=20) is None


def test_probe_earliest_binary_search_and_fastapi_routes(tmp_path: Path):
    day_ms = 86_400_000
    list_ms = 1_577_836_800_000  # 2020-01-01T00:00:00Z
    true_genesis = list_ms + 40 * day_ms  # actual candle history starts 40 days after listTime
    now_ms = true_genesis + 400 * day_ms

    series = {
        "ETH-USDT-SWAP": {
            "1D": _gen_series(true_genesis, 395, "1D"),
            "12H": _gen_series(true_genesis + 12 * 3600_000, 780, "12H"),
        }
    }
    http_get, calls = _make_fake_exchange(series, {"ETH-USDT-SWAP": list_ms})
    store = FullHistoryStore(tmp_path, http_get=http_get, clock=lambda: now_ms, page_delay_sec=0.0, auto_top_n=0)

    app = FastAPI()
    install(app, store)
    client = TestClient(app)

    r_earliest = client.get("/api/full-history/earliest", params={"symbol": "ETH-USDT-SWAP", "period": "12H"})
    assert r_earliest.status_code == 200
    assert r_earliest.json()["earliest_ms"] == true_genesis + 12 * 3600_000
    first_call_count = len(calls)
    assert first_call_count <= 20

    # Second call uses SQLite earliest_cache (0 extra HTTP calls)
    r_cached = client.get("/api/full-history/earliest", params={"symbol": "ETH-USDT-SWAP", "period": "12H"})
    assert r_cached.status_code == 200
    assert r_cached.json()["earliest_ms"] == true_genesis + 12 * 3600_000
    assert len(calls) == first_call_count

    # Download endpoint registers symbol & returns overview payload compatible with Swift decoder
    r_dl = client.post("/api/full-history/download", json={"symbol": "ETH-USDT-SWAP"})
    assert r_dl.status_code == 200
    body = r_dl.json()
    assert body["selected"]["symbol"] == "ETH-USDT-SWAP"
    assert body["selected"]["status"] == "queued"

    # Candles cache miss returns clean source="miss"
    r_miss = client.get("/api/full-history/candles", params={"symbol": "ETH-USDT-SWAP", "period": "5m"})
    assert r_miss.status_code == 200
    assert r_miss.json()["source"] == "miss"

    # Invalid symbol returns 400
    r_bad = client.post("/api/full-history/download", json={"symbol": "INVALID"})
    assert r_bad.status_code == 400
