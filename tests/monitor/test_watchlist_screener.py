import json
import sqlite3
import threading
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from yoyo.monitor.trendline_break_feed import BAR_MS, _cloud_direction
from yoyo.monitor.trendline_break_rules import FOUR_HOUR_MS, live_display_line
from yoyo.monitor.watchlist_screener import WatchlistScreener, install


def test_cloud_direction_respects_warmup_and_gaps():
    step = BAR_MS["4H"]
    t0 = 1_700_000_000_000 // step * step
    # Fewer than 50 bars -> unready (0)
    short = [{"t": t0 + i * step, "c": 100.0 + i} for i in range(49)]
    assert _cloud_direction(short, step) == 0

    # Uptrend >= 50 contiguous bars -> bull (+1)
    bull = [{"t": t0 + i * step, "c": 100.0 + i * 0.5} for i in range(60)]
    assert _cloud_direction(bull, step) == 1

    # Downtrend >= 50 contiguous bars -> bear (-1)
    bear = [{"t": t0 + i * step, "c": 200.0 - i * 0.5} for i in range(60)]
    assert _cloud_direction(bear, step) == -1

    # Gap near tail resets warmup -> unready (0)
    gapped = bull[:40] + [{"t": t0 + (45 + i) * step, "c": 150.0 + i} for i in range(20)]
    assert _cloud_direction(gapped, step) == 0


def test_live_display_line_keeps_active_and_broken_extended_lines():
    # Build synthetic 4H series with 3 declining pivot highs forming a clean resistance line
    base = 1_700_000_000_000 // FOUR_HOUR_MS * FOUR_HOUR_MS
    n = 160
    bars = []
    # Pivots at x=20 (h=120), x=55 (h=106), x=100 (h=88) -> exact slope -0.4 per bar: y(x) = 128 - 0.4*x
    pivot_x = {20, 55, 100}
    for x in range(n):
        line_y = 128.0 - 0.4 * x
        if x in pivot_x:
            hi = line_y
            cl = line_y - 2.0
            op = line_y - 2.5
            lo = line_y - 4.0
        else:
            hi = line_y - 4.0
            cl = line_y - 5.5
            op = line_y - 5.0
            lo = line_y - 7.0
        bars.append({"time": base + x * FOUR_HOUR_MS, "open": op, "high": hi, "low": lo, "close": cl})

    # Active (unbroken) right after bar 130
    asof_active = base + 131 * FOUR_HOUR_MS
    active_line = live_display_line(bars[:131], asof_active)
    assert active_line is not None
    assert active_line["broken"] is False

    # Now append 3 breakout bars well above the line -> 2 consecutive 4H closes retire resistance line,
    # yet chart `isLive` keeps it extended as `broken=True` so price is visibly ABOVE the trendline.
    broken_bars = list(bars)
    for k in range(3):
        x = n + k
        line_y = 128.0 - 0.4 * x
        broken_bars.append({
            "time": base + x * FOUR_HOUR_MS,
            "open": line_y + 10.0, "high": line_y + 18.0, "low": line_y + 8.0, "close": line_y + 16.0,
        })
    asof_broken = base + (n + 3) * FOUR_HOUR_MS
    ext_line = live_display_line(broken_bars, asof_broken)
    assert ext_line is not None
    assert ext_line["broken"] is True


def test_watchlist_screener_endpoint_aggregates_all_dimensions(tmp_path):
    now = 1_796_050_000_000
    # 1. Seed cloud-signals.sqlite3 checkpoints (12H EMA20/50)
    with sqlite3.connect(str(tmp_path / "cloud-signals.sqlite3")) as db:
        db.execute("CREATE TABLE checkpoints (symbol TEXT PRIMARY KEY, boundary INTEGER, ema_state TEXT)")
        db.execute(
            "INSERT INTO checkpoints VALUES (?,?,?)",
            ("BTC-USDT-SWAP", now, json.dumps({"ema20": 70000.0, "ema50": 68000.0, "ready": True})),
        )
        db.execute(
            "INSERT INTO checkpoints VALUES (?,?,?)",
            ("AAPL-USDT-SWAP", now, json.dumps({"ema20": 210.0, "ema50": 225.0, "ready": True})),
        )

    # 2. Fake MondayFibService (instrument_meta + touches book)
    class FakeBook:
        def records_since(self, since_ms):
            return [
                {
                    "week": "2026-11-23", "symbol": "BTC-USDT-SWAP", "side": "lower",
                    "level": 60000.0, "price": 59900.0,
                    "candle_ms": now - 12 * 3_600_000, "observed_ms": now - 12 * 3_600_000 + 1000,
                }
            ]

    monday_fib = SimpleNamespace(
        lock=threading.RLock(),
        symbols=("BTC-USDT-SWAP", "AAPL-USDT-SWAP", "XAU-USDT-SWAP"),
        instrument_meta={
            "BTC-USDT-SWAP": {"cat": "1", "rule": "normal"},
            "AAPL-USDT-SWAP": {"cat": "3", "rule": "normal"},
            "XAU-USDT-SWAP": {"cat": "4", "rule": "normal"},
        },
        book=FakeBook(),
    )

    # 3. Fake TrendlineBreakFeed screener_states (4H/1H cloud + live 4H trendline)
    tl_feed = SimpleNamespace(
        screener_states=lambda: {
            "BTC-USDT-SWAP": {
                "c4": 1, "c1": -1,
                "tl": {"a_ms": now - 100 * FOUR_HOUR_MS, "a_price": 72000.0,
                       "b_ms": now - 20 * FOUR_HOUR_MS, "b_price": 66000.0, "broken": False},
            },
            "XAU-USDT-SWAP": {"c4": -1, "c1": -1, "tl": None},
        }
    )

    # 4. Fake TouchReclaimReader
    reader = SimpleNamespace(
        project=lambda events, now_ms: [
            {
                **ev,
                "reclaims": {
                    "1H": {"status": "not_reclaimed"},
                    "4H": {"status": "reclaimed"},
                    "12H": {"status": "reclaimed"},
                },
            }
            for ev in events
        ]
    )

    screener = WatchlistScreener(
        tmp_path, monday_fib=monday_fib, trendline_breaks=tl_feed,
        touch_reclaim_reader=reader, clock=lambda: now,
    )
    app = FastAPI()
    install(app, screener)
    client = TestClient(app)

    res = client.get("/api/watchlist-screener?days=3")
    assert res.status_code == 200
    data = res.json()
    assert data["schema"] == "watchlist_screener.v1"
    assert data["coverage"]["symbols"] == 3
    assert data["coverage"]["trendlines_active"] == 1
    assert data["coverage"]["monday_touches"] == 1

    btc = data["items"]["BTC-USDT-SWAP"]
    assert btc["cat"] == "1"
    assert btc["c12"] == 1 and btc["c4"] == 1 and btc["c1"] == -1
    assert btc["tl"]["a_price"] == 72000.0
    assert btc["mr"] == [{"s": "l", "t": now - 12 * 3_600_000, "r1": -1, "r4": 1, "r12": 1}]

    assert data["items"]["AAPL-USDT-SWAP"]["cat"] == "3"
    assert data["items"]["AAPL-USDT-SWAP"]["c12"] == -1
    assert data["items"]["XAU-USDT-SWAP"]["cat"] == "4"
