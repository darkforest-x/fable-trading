"""Unit tests for 24h all-market Playbook V3.0 Scheme-B intrabar touch alert service & 2H/1W periods."""
from __future__ import annotations

from contextlib import closing

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from yoyo.monitor.alert_rules import AlertRulesService, install as install_alert_rules
from yoyo.monitor.chart_periods import PERIODS, native_bar, step_ms
from yoyo.monitor.monday_fib import FRESH_MS
from yoyo.monitor.monday_fib_service import MondayFibService
from yoyo.monitor.playbook_v3_alerts import (
    PlaybookV3AlertService,
    TICKER_TTL_MS,
    detect_active_m1_setups,
    detect_m1_full_state,
    install as install_pv3,
)
from yoyo.monitor.watchlist_screener import WatchlistScreener, install as install_screener


def _make_m1d_bars_and_week(mon_start_ms: int):
    """Build synthetic 1H closed bars with a clean MonH sweep + 2/2 Swing MSB confirmation."""
    step = 3_600_000
    ready_ms = mon_start_ms + 24 * step
    expires_ms = mon_start_ms + 7 * 24 * step
    mon_low, mon_high = 90.0, 100.0
    upper_1618, lower_1618 = 106.18, 83.82

    bars = []
    for i in range(24):
        bars.append({
            "time": mon_start_ms + i * step,
            "open": 95.0, "high": 98.0, "low": 92.0, "close": 95.5,
        })
    seq = [
        (95.5, 97.0, 95.2, 96.5),   # 0 armed inside upper half (> Mid 95.0) -> clean M1-D top reversal
        (96.5, 98.5, 96.0, 98.0),   # 1
        (98.0, 99.0, 97.6, 98.2),   # 2 (p-2)
        (98.2, 99.2, 97.4, 97.8),   # 3 (p-1)
        (97.8, 98.5, 97.0, 98.3),   # 4 (True 2/2 Swing Low = 97.0)
        (98.3, 99.5, 97.8, 99.2),   # 5 (p+1)
        (99.2, 100.5, 98.8, 100.2), # 6 (p+2 confirms Swing Low 97.0, sweeps MonH 100.0)
        (100.2, 103.5, 99.8, 101.8),# 7 (sweep peak 103.5)
        (101.8, 102.0, 96.0, 96.2), # 8 (confirm bar: close 96.2 < MSB 97.0 & < MonH 100.0 & > Mid 95.0)
    ]
    for i, (o, h, l, c) in enumerate(seq):
        bars.append({
            "time": ready_ms + i * step,
            "open": o, "high": h, "low": l, "close": c,
        })
    week = {
        "week_key": "2026-11-30",
        "start_ms": mon_start_ms,
        "ready_ms": ready_ms,
        "expires_ms": expires_ms,
        "high": mon_high,
        "low": mon_low,
        "upper": upper_1618,
        "lower": lower_1618,
    }
    return bars, week


def test_chart_periods_include_2h_and_1w():
    assert "2H" in PERIODS
    assert "1W" in PERIODS
    assert native_bar("2H") == "2H"
    assert native_bar("1W") == "1Wutc"
    assert step_ms("2H") == 2 * 3_600_000
    assert step_ms("1W") == 7 * 86_400_000


@pytest.mark.parametrize("source", ["monday_fib", "scalar", "ticker"])
def test_detect_active_m1_setups_and_scheme_b_intrabar_touch(tmp_path, monkeypatch, source):
    import yoyo.monitor.playbook_v3_alerts as pv3_mod

    # Prevent any real outbound push notifications during unit tests
    monkeypatch.setattr(pv3_mod, "tg_credentials", lambda: None)
    monkeypatch.setattr(pv3_mod, "bark_credentials", lambda _p: None)

    mon_start_ms = 1_796_014_800_000
    bars, week = _make_m1d_bars_and_week(mon_start_ms)
    confirm_close_ms = bars[-1]["time"] + 3_600_000
    now_ms = confirm_close_ms + 300_000

    zones = detect_active_m1_setups(
        bars,
        step=3_600_000,
        mon_high=week["high"],
        mon_low=week["low"],
        upper_1618=week["upper"],
        lower_1618=week["lower"],
        start_ms=week["start_ms"],
        ready_ms=week["ready_ms"],
        expires_ms=week["expires_ms"],
        symbol="ETH-USDT-SWAP",
        timeframe="1H",
        week_key=week["week_key"],
        now_ms=now_ms,
    )
    assert len(zones) == 1
    z = zones[0]
    assert z["side"] == "short"
    assert z["kind"] == "M1-D"
    # V1-exact crisp Supply zone: bounded at MonH - 0.15 * span = 98.5 (never bloated down to deep MSB)
    assert z["zone_low"] == 98.5
    assert z["zone_high"] == 103.5
    assert abs(z["msb_price"] - 97.0) < 1e-6

    clock = [now_ms]
    rules = AlertRulesService(tmp_path, clock=lambda: clock[0])
    app = FastAPI()
    install_alert_rules(app, rules)

    sym = "ETH-USDT-SWAP"
    fib = MondayFibService(tmp_path)
    fib.symbols = (sym,)
    live_quotes = {}
    tickers = {sym: {"last": 98.0, "turnover_musd": 500.0}}

    def update_price(price):
        if source == "monday_fib":
            # Include a wick inside Supply even when the current price is outside.
            raw = [str(clock[0]), "98", "102", "97", str(price), "1", "1", "100", "0"]
            fib.on_candle(sym, raw, clock[0])
            live_quotes.update(fib.quotes)
        elif source == "scalar":
            live_quotes[sym] = price
        else:
            tickers[sym]["last"] = price

    svc = PlaybookV3AlertService(
        tmp_path,
        quotes_fn=lambda: live_quotes,
        clock=lambda: clock[0],
        sender=lambda *a, **k: None,
    )
    install_pv3(app, svc)
    client = TestClient(app)

    snap = client.get("/api/alert-rules").json()
    pv3_rule = next(r for r in snap["rules"] if r["id"] == "playbook_v3_retest_15m")
    assert pv3_rule["enabled"] is True
    assert pv3_rule["params"]["scope"] == "all"
    assert pv3_rule["params"]["direction"] == "both"
    assert pv3_rule["params"]["min_score"] == 0

    with closing(svc._connect()) as db, db:
        db.execute(
            """INSERT OR IGNORE INTO pending_zones(
                   pending_key, symbol, timeframe, week_key, kind, side,
                   confirm_open_ms, confirm_close_ms, zone_low, zone_high,
                   bound_price, sweep_extreme, deep_price, stop_price, mid_price,
                   opp_target, msb_price, swept_1618, has_pre_fvg, is_top20,
                   expires_ms, status, created_ms
               ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'watching',?)""",
            (
                z["pending_key"], z["symbol"], z["timeframe"], z["week_key"],
                z["kind"], z["side"], z["confirm_open_ms"], z["confirm_close_ms"],
                z["zone_low"], z["zone_high"], z["bound_price"], z["sweep_extreme"],
                z["deep_price"], z["stop_price"], z["mid_price"], z["opp_target"],
                z["msb_price"], int(z["swept_1618"]), int(z["has_pre_fvg"]),
                int(z["is_top20"]), z["expires_ms"], now_ms,
            ),
        )

    st0 = client.get("/api/playbook-v3-alerts").json()
    assert st0["watching_count"] == 1
    assert len(st0["recent_triggered"]) == 0

    update_price(98.0)

    # Price still at 98.0 (below V1 Supply low 98.5) -> must NOT trigger
    fired0 = svc._evaluate_live_zone_touches(clock[0], pv3_rule["params"], [], tickers)
    assert fired0 == []

    # Price touches Supply intrabar at 101.2 (>= 100.0, >= 30% line 101.05) -> MUST trigger immediately!
    clock[0] += 60_000
    update_price(101.2)
    fired1 = svc._evaluate_live_zone_touches(clock[0], pv3_rule["params"], [], tickers)
    assert len(fired1) == 1
    assert fired1[0]["symbol"] == "ETH-USDT-SWAP"
    assert fired1[0]["side"] == "short"
    assert fired1[0]["price"] == 101.2

    # Second poll -> strictly deduplicated (never double-fires)
    clock[0] += 10_000
    fired2 = svc._evaluate_live_zone_touches(clock[0], pv3_rule["params"], [], tickers)
    assert fired2 == []

    st1 = client.get("/api/playbook-v3-alerts").json()
    assert st1["watching_count"] == 0
    assert len(st1["recent_triggered"]) == 1

    # Persisted into unified trigger timeline
    triggers = client.get("/api/alert-rules/triggers").json()
    assert any(t["rule_id"] == "playbook_v3_retest_15m" and t["symbol"] == "ETH-USDT-SWAP" for t in triggers["items"])


def _watch_short_zones(svc, now, symbols):
    with closing(svc._connect()) as db, db:
        db.executemany(
            """INSERT INTO pending_zones(
                   pending_key, symbol, timeframe, week_key, kind, side,
                   confirm_open_ms, confirm_close_ms, zone_low, zone_high, bound_price,
                   sweep_extreme, deep_price, stop_price, mid_price, opp_target,
                   msb_price, expires_ms, created_ms
               ) VALUES (?, ?, '1H', '2026-11-30', 'M1-D', 'short',
                         ?, ?, 99, 104, 99, 104, 101, 104.156, 95, 90, 97, ?, ?)""",
            [(s, s, now - 3_900_000, now - 300_000, now + 600_000, now) for s in symbols],
        )


def test_quote_validation_is_local_to_each_zone(tmp_path, monkeypatch):
    now = 1_796_100_000_000
    quotes = {
        "ETH": {"price": 100.1, "received_ms": now - FRESH_MS},
        "BAD": {"price": {}, "received_ms": now},
        "STALE": {"price": 103.0, "received_ms": now - FRESH_MS - 1},
        "MISSING": {"price": 103.0},
        "FUTURE": {"price": 103.0, "received_ms": now + 1},
        "ZERO": {"price": 0.0, "received_ms": now},
        "BOOL": True,
        "INF": float("inf"),
        "NAN": float("nan"),
        "FALLBACK": {"price": 103.0, "received_ms": now - FRESH_MS - 1},
        "SOL": {"price": 101.2, "received_ms": now},
    }
    svc = PlaybookV3AlertService(tmp_path, quotes_fn=lambda: quotes)
    _watch_short_zones(svc, now, quotes)
    ticks = {"FALLBACK": {"last": 100.5}, "BAD": {"last": "invalid"}}
    monkeypatch.setattr(svc, "_deliver_touch", lambda row, **kw: (row["symbol"], kw["px"]))
    events = svc._evaluate_live_zone_touches(now, {}, [], ticks)
    assert sorted(events) == [("ETH", 100.1), ("FALLBACK", 100.5), ("SOL", 101.2)]
    assert svc.status_snapshot()["watching_count"] == len(quotes)


def test_tick_observes_post_scan_prices_and_rejects_expired_ticker(tmp_path, monkeypatch):
    now = 1_796_100_000_000
    clock = [now]
    quotes = {}
    svc = PlaybookV3AlertService(tmp_path, clock=lambda: clock[0], quotes_fn=lambda: quotes)
    _watch_short_zones(svc, now, ["ETH", "SOL"])
    svc._tickers = {"ETH": {"last": 98.0}, "SOL": {"last": 102.0}}
    svc._tickers_ms = now

    def slow_scan(*args):
        clock[0] += TICKER_TTL_MS + 1
        quotes["ETH"] = {"price": 101.2, "received_ms": clock[0]}

    monkeypatch.setattr(svc, "_scan_due_structures", slow_scan)
    monkeypatch.setattr(svc, "_deliver_touch", lambda row, **kw: (row["symbol"], kw["now"]))
    assert svc.tick() == [("ETH", clock[0])]


def test_unavailable_quote_feed_does_not_replay_old_prices(tmp_path, monkeypatch, caplog):
    now = 1_796_100_000_000

    def unavailable():
        raise RuntimeError("private feed details")

    svc = PlaybookV3AlertService(tmp_path, quotes_fn=unavailable)
    _watch_short_zones(svc, now, ["EXPIRED", "NEW", "VALID"])
    with closing(svc._connect()) as db, db:
        db.execute("UPDATE pending_zones SET expires_ms=? WHERE symbol='EXPIRED'", (now,))
        db.execute("UPDATE pending_zones SET confirm_close_ms=? WHERE symbol='NEW'", (now,))
    ticks = {s: {"last": 101.0} for s in ("EXPIRED", "NEW", "VALID")}
    monkeypatch.setattr(svc, "_deliver_touch", lambda row, **kw: row["symbol"])
    assert svc._evaluate_live_zone_touches(now, {}, [], ticks, ticker_ms=now - 1) == ["VALID"]
    assert {row["symbol"] for row in svc.status_snapshot()["watching"]} == {"NEW", "VALID"}
    assert "RuntimeError" in caplog.text and "private feed details" not in caplog.text


def test_demand_uses_current_price_after_confirmation_only(tmp_path, monkeypatch):
    now = 1_796_100_000_000
    quotes = {"ETH": {"price": 93.0, "low": 90.0, "received_ms": now - 1}}
    svc = PlaybookV3AlertService(tmp_path, quotes_fn=lambda: quotes)
    _watch_short_zones(svc, now, ["ETH"])
    with closing(svc._connect()) as db, db:
        db.execute("""UPDATE pending_zones SET side='long', kind='M1-C', confirm_close_ms=?,
                      zone_low=90, zone_high=94, bound_price=94, sweep_extreme=90,
                      deep_price=92, stop_price=89.865, opp_target=100, msb_price=93""", (now,))
    monkeypatch.setattr(svc, "_deliver_touch", lambda row, **kw: (kw["px"], kw["is_deep"]))
    assert svc._evaluate_live_zone_touches(now, {}, [], {}) == []
    quotes["ETH"]["received_ms"] = now
    assert svc._evaluate_live_zone_touches(now, {}, [], {}) == [(93.0, False)]


def test_one_zone_failure_does_not_abort_the_poll(tmp_path, monkeypatch, caplog):
    now = 1_796_100_000_000
    quotes = {s: 100.0 for s in ("A", "B", "C")}
    svc = PlaybookV3AlertService(tmp_path, quotes_fn=lambda: quotes)
    _watch_short_zones(svc, now, quotes)

    def deliver(row, **kwargs):
        if row["symbol"] == "B":
            raise ValueError("bad row")
        return row["symbol"]

    monkeypatch.setattr(svc, "_deliver_touch", deliver)
    assert sorted(svc._evaluate_live_zone_touches(now, {}, [], {})) == ["A", "C"]
    assert "B" in caplog.text and "ValueError" in caplog.text


def test_playbook_v3_min_score_and_custom_alert_creation(tmp_path):
    now = [1_796_100_000_000]
    rules = AlertRulesService(tmp_path, clock=lambda: now[0])
    app = FastAPI()
    install_alert_rules(app, rules)
    client = TestClient(app)

    upd = client.put(
        "/api/alert-rules/playbook_v3_retest_15m",
        json={"enabled": True, "params": {"direction": "short", "min_score": 70, "timeframes": ["15m", "1H", "4H"]}},
    )
    assert upd.status_code == 200
    rule = next(r for r in upd.json()["rules"] if r["id"] == "playbook_v3_retest_15m")
    assert rule["params"]["direction"] == "short"
    assert rule["params"]["min_score"] == 70
    assert rule["params"]["timeframes"] == ["15m", "1H", "4H"]

    created = client.post(
        "/api/alert-rules/custom",
        json={
            "kind": "playbook_v3",
            "target_scope": "symbol",
            "symbol": "BTC-USDT-SWAP",
            "timeframes": ["1H", "2H"],
            "direction": "both",
            "note": "BTC V3 Supply/Demand",
        },
    )
    assert created.status_code == 200
    customs = created.json()["custom_alerts"]
    assert any(c["kind"] == "playbook_v3" and c["symbol"] == "BTC-USDT-SWAP" for c in customs)


def test_m1b_classification_and_watchlist_screener_pv3_integration(tmp_path):
    mon_start_ms = 1_796_014_800_000
    step = 3_600_000
    ready_ms = mon_start_ms + 24 * step
    expires_ms = mon_start_ms + 7 * 24 * step
    bars = [
        {"time": mon_start_ms + i * step, "open": 95.0, "high": 99.0, "low": 91.0, "close": 96.0}
        for i in range(24)
    ]
    # Classic M1-B structure: dips into lower half (< Mid 95) WITHOUT breaking MonL 90 (leaving untapped low liquidity!),
    # then rallies above MonH 100 and breaks MSB 97.5!
    seq = [
        (96.0, 97.0, 92.5, 93.0),   # dips into lower half (92.5 < Mid 95) while holding above MonL 90!
        (93.0, 96.0, 92.8, 95.8),
        (95.8, 99.0, 95.5, 98.5),
        (98.5, 99.2, 98.0, 98.4),
        (98.4, 98.9, 97.5, 98.6),   # 2/2 Swing Low = 97.5
        (98.6, 99.8, 98.1, 99.4),
        (99.4, 102.5, 99.2, 101.2), # Sweeps MonH 100 (NOT +1.618 106.18) -> M1-B!
        (101.2, 101.5, 96.5, 96.8), # Breaks MSB 97.5 -> confirmed M1-B!
    ]
    for i, (o, h, l, c) in enumerate(seq):
        bars.append({"time": ready_ms + i * step, "open": o, "high": h, "low": l, "close": c})

    now_ms = bars[-1]["time"] + step + 60_000
    zones, radar = detect_m1_full_state(
        bars,
        step=step,
        mon_high=100.0,
        mon_low=90.0,
        upper_1618=106.18,
        lower_1618=83.82,
        start_ms=mon_start_ms,
        ready_ms=ready_ms,
        expires_ms=expires_ms,
        symbol="BTC-USDT-SWAP",
        timeframe="1H",
        week_key="2026-11-30",
        now_ms=now_ms,
    )
    assert len(zones) == 1
    assert zones[0]["kind"] == "M1-B"
    assert radar is not None
    assert radar["kind"] == "M1-B"
    assert radar["stage"] == "msb_wait"

    # Persist into PlaybookV3AlertService live_radar_states and verify WatchlistScreener exposes `pv3`
    svc = PlaybookV3AlertService(tmp_path, clock=lambda: now_ms, sender=lambda *a, **k: None)
    with closing(svc._connect()) as db, db:
        db.execute(
            """INSERT OR REPLACE INTO live_radar_states(
                   symbol, kind, side, stage, score, timeframe, week_key, updated_ms
               ) VALUES (?,?,?,?,?,?,?,?)""",
            ("SOL-USDT-SWAP", "M1-C", "long", "watching", 60, "1H", "2026-11-30", now_ms),
        )
        db.execute(
            """INSERT OR REPLACE INTO live_radar_states(
                   symbol, kind, side, stage, score, timeframe, week_key, updated_ms
               ) VALUES (?,?,?,?,?,?,?,?)""",
            ("BTC-USDT-SWAP", "M1-B", "short", "msb_wait", 75, "1H", "2026-11-30", now_ms),
        )

    screener = WatchlistScreener(
        tmp_path,
        monday_fib=None,
        trendline_breaks=None,
        playbook_v3_alerts=svc,
        clock=lambda: now_ms,
    )
    app = FastAPI()
    install_screener(app, screener)
    client = TestClient(app)
    res = client.get("/api/watchlist-screener").json()
    assert res["coverage"]["playbook_v3"] == 2
    assert res["items"]["SOL-USDT-SWAP"]["pv3"] == {"k": "M1-C", "s": "long", "st": "watching", "sc": 60, "tf": "1H"}
    assert res["items"]["BTC-USDT-SWAP"]["pv3"] == {"k": "M1-B", "s": "short", "st": "msb_wait", "sc": 75, "tf": "1H"}


def test_cross_language_golden_fixture_parity():
    import json
    from pathlib import Path
    fixture_path = Path(__file__).resolve().parents[1] / "fixtures" / "playbook_v3_golden_cases.json"
    cases = json.loads(fixture_path.read_text(encoding="utf-8"))
    assert len(cases) >= 5
    for c in cases:
        zones, radar = detect_m1_full_state(
            c["bars"],
            step=3_600_000,
            mon_high=c["mon_high"],
            mon_low=c["mon_low"],
            upper_1618=c["upper_1618"],
            lower_1618=c["lower_1618"],
            start_ms=c["start_ms"],
            ready_ms=c["ready_ms"],
            expires_ms=c["expires_ms"],
            symbol=c["symbol"],
            timeframe="1H",
            week_key=c["week_key"],
            now_ms=c["now_ms"],
            tl_info=c.get("tl_info"),
        )
        assert len(zones) == 1, f"Case {c['name']} expected 1 zone"
        z = zones[0]
        exp = c["expected"]
        assert z["kind"] == exp["kind"], f"Case {c['name']} kind mismatch"
        assert z["side"] == exp["side"], f"Case {c['name']} side mismatch"
        assert abs(z["msb_price"] - exp["msb_price"]) < 1e-4, f"Case {c['name']} msb mismatch"
        assert abs(z["zone_low"] - exp["zone_low"]) < 1e-4, f"Case {c['name']} zone_low mismatch"
        assert abs(z["zone_high"] - exp["zone_high"]) < 1e-4, f"Case {c['name']} zone_high mismatch"
        assert bool(z["has_tl4h"]) is bool(exp["has_tl4h"]), f"Case {c['name']} has_tl4h mismatch"
        assert radar is not None and abs(radar["zone_low"] - exp["zone_low"]) < 1e-4


def test_m4a_m2_detection_tl4h_btc_resonance_and_screener_payload(tmp_path):
    from yoyo.monitor.playbook_v3_alerts import compute_quality_score

    # 1) Resonance & TL4H score formula 1:1 parity with Swift
    s_mod, g_mod = compute_quality_score(
        is_top20=True, has_pre_fvg=True, swept_1618=False,
        is_deep=True, is_edge=False, retest_delay_ms=2 * 3_600_000,
        has_tl4h=True, same_week_resonance=8,
    )
    assert s_mod == 100 and g_mod == "S"  # 45+15+15+15+10+10+10 clamped to 100
    s_solo, _ = compute_quality_score(
        is_top20=False, has_pre_fvg=False, swept_1618=False,
        is_deep=False, is_edge=True, retest_delay_ms=None,
        has_tl4h=False, same_week_resonance=2,
    )
    assert s_solo == 48  # 45 + 8 - 5

    # 2) M2-D (4H resistance trendline fakeout) + M4-A (panic flush + 2/2 SH bounce + HL + MSB break)
    mon_start_ms = 1_796_014_800_000
    step = 3_600_000
    ready_ms = mon_start_ms + 24 * step
    expires_ms = mon_start_ms + 7 * 24 * step
    base_bars = [
        {"time": mon_start_ms + i * step, "open": 100.0, "high": 105.0, "low": 95.0, "close": 100.0}
        for i in range(24)
    ]
    tl_m2 = {"a_ms": mon_start_ms, "a_price": 104.0, "b_ms": ready_ms, "b_price": 102.0, "broken": False}
    m2d_bars = list(base_bars) + [
        {"time": ready_ms + 0 * step, "open": 101.0, "high": 103.5, "low": 100.8, "close": 103.0},  # breaks above ~102
        {"time": ready_ms + 1 * step, "open": 103.6, "high": 104.2, "low": 103.6, "close": 103.8},  # pushes cleanly above tl -> postHigh = 104.2
        {"time": ready_ms + 2 * step, "open": 103.8, "high": 103.9, "low": 99.5, "close": 99.8},   # closes below tl & bi.low -> M2-D trap!
    ]
    _, radar_m2d = detect_m1_full_state(
        m2d_bars, step=step, mon_high=105.0, mon_low=95.0, upper_1618=111.18, lower_1618=88.82,
        start_ms=mon_start_ms, ready_ms=ready_ms, expires_ms=expires_ms,
        symbol="ARB-USDT-SWAP", timeframe="1H", week_key="2026-11-30",
        now_ms=m2d_bars[-1]["time"] + step, tl_info=tl_m2, btc_dir=-1,
    )
    assert radar_m2d is not None and radar_m2d["kind"] == "M2-D"
    assert radar_m2d["has_tl4h"] is True and radar_m2d["btc_aligned"] is True
    assert radar_m2d["zone_low"] is not None and radar_m2d["zone_high"] == 104.2

    # 2b) M4-A (panic flush >= 5.5% below MonL + 2/2 SH bounce + >=30% pullback Higher Low + MSB break)
    m4a_bars = list(base_bars) + [
        {"time": ready_ms + 0 * step, "open": 95.0, "high": 95.5, "low": 88.0, "close": 89.0},   # flushLow = 88.0 (-16% from 105!)
        {"time": ready_ms + 1 * step, "open": 89.0, "high": 90.5, "low": 88.8, "close": 90.2},
        {"time": ready_ms + 2 * step, "open": 90.2, "high": 92.0, "low": 90.0, "close": 91.5},
        {"time": ready_ms + 3 * step, "open": 91.5, "high": 94.0, "low": 91.2, "close": 93.2},   # 2/2 Swing High bHi = 94.0
        {"time": ready_ms + 4 * step, "open": 93.2, "high": 93.5, "low": 91.8, "close": 92.0},
        {"time": ready_ms + 5 * step, "open": 92.0, "high": 92.5, "low": 90.8, "close": 91.2},   # HL = 90.8 (<= 94 - 0.3*(6) = 92.2)
        {"time": ready_ms + 6 * step, "open": 91.2, "high": 95.2, "low": 91.0, "close": 94.8},   # breaks MSB 94.0!
    ]
    _, radar_m4a = detect_m1_full_state(
        m4a_bars, step=step, mon_high=105.0, mon_low=95.0, upper_1618=111.18, lower_1618=88.82,
        start_ms=mon_start_ms, ready_ms=ready_ms, expires_ms=expires_ms,
        symbol="SOL-USDT-SWAP", timeframe="1H", week_key="2026-11-30",
        now_ms=m4a_bars[-1]["time"] + step, btc_dir=1,
    )
    assert radar_m4a is not None and radar_m4a["kind"] == "M4-A"
    assert radar_m4a["side"] == "long" and radar_m4a["btc_aligned"] is True
    assert radar_m4a["zone_low"] == 90.8 and radar_m4a["msb_price"] == 94.0

    # 3) Verify screener_states exposes zl/zh/msb/tl/btc/res
    now_ms = m2d_bars[-1]["time"] + step
    svc = PlaybookV3AlertService(tmp_path, clock=lambda: now_ms, sender=lambda *a, **k: None)
    with closing(svc._connect()) as db, db:
        db.execute(
            """INSERT OR REPLACE INTO live_radar_states(
                   symbol, kind, side, stage, score, timeframe, week_key,
                   zone_low, zone_high, msb_price, tl4h, btc_aligned, resonance, updated_ms
               ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            ("BTC-USDT-SWAP", "M1-D", "short", "msb_wait", 90, "1H", "2026-11-30",
             60280.0, 61485.0, 60200.0, 1, 1, 8, now_ms),
        )
    st = svc.screener_states(now_ms)
    assert st["BTC-USDT-SWAP"] == {
        "k": "M1-D", "s": "short", "st": "msb_wait", "sc": 90, "tf": "1H",
        "zl": 60280.0, "zh": 61485.0, "msb": 60200.0, "tl": 1, "btc": 1, "res": 8,
    }


def test_resonance_filters_stocks_watching_and_non_m1(tmp_path):
    """Same-week resonance only counts confirmed crypto M1 signals (msb_wait/triggered), excluding stocks/watching/M4."""
    from types import SimpleNamespace

    now_ms = 1_796_500_000_000
    mock_monday = SimpleNamespace(
        instrument_meta={
            "BTC-USDT-SWAP": {"cat": "1"},
            "ETH-USDT-SWAP": {"cat": "1"},
            "PYPL-USDT-SWAP": {"cat": "3"},
            "NVDL-USDT-SWAP": {"cat": "3"},
        }
    )
    svc = PlaybookV3AlertService(
        tmp_path, monday_fib=mock_monday, clock=lambda: now_ms, sender=lambda *a, **k: None
    )
    with closing(svc._connect()) as db, db:
        rows = [
            # Confirmed crypto M1-C/M1-D -> counted (1 long, 1 short)
            ("BTC-USDT-SWAP", "M1-C", "long", "msb_wait", 85, "1H", "2026-12-01", 90.0, 95.0, 96.0, 0, 1, 0, now_ms),
            ("ETH-USDT-SWAP", "M1-D", "short", "triggered", 90, "1H", "2026-12-01", 3000.0, 3100.0, 2980.0, 1, 1, 0, now_ms),
            # Watching M1 -> excluded
            ("SOL-USDT-SWAP", "M1-C", "long", "watching", 70, "1H", "2026-12-01", None, None, None, 0, 0, 0, now_ms),
            # M4 -> excluded
            ("NEAR-USDT-SWAP", "M4-A", "long", "triggered", 82, "1H", "2026-12-01", 2.5, 2.7, 2.8, 0, 1, 0, now_ms),
            # Stock swap -> excluded (cat == 3 via _is_stock_symbol)
            ("PYPL-USDT-SWAP", "M1-C", "long", "msb_wait", 80, "1H", "2026-12-01", 67.0, 68.0, 69.0, 0, 0, 0, now_ms),
            ("NVDL-USDT-SWAP", "M1-C", "long", "triggered", 80, "1H", "2026-12-01", 11.0, 12.0, 12.5, 0, 0, 0, now_ms),
        ]
        db.executemany(
            """INSERT OR REPLACE INTO live_radar_states(
                   symbol, kind, side, stage, score, timeframe, week_key,
                   zone_low, zone_high, msb_price, tl4h, btc_aligned, resonance, updated_ms
               ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            rows,
        )
        res = svc._same_week_resonance(db, "2026-12-01", now_ms)
    assert res == {"long": 1, "short": 1}


def test_m1_strategy_booklets_api_and_history():
    """Verify the 3 read-only M1 research strategy booklets load via strategy_backtest API."""
    from yoyo.monitor import strategy_backtest, strategy_playbook_m1

    for track in strategy_playbook_m1.TRACKS:
        res = strategy_backtest.page(track, limit=5)
        assert res["track"] == track
        assert res["total"] > 0
        assert len(res["rows"]) > 0
        first = res["rows"][0]
        candles = strategy_backtest.candles(track, first["id"], "1H")
        assert candles["track"] == track
        assert len(candles["candles"]) > 10
        assert len(candles["weekly_ranges"]) >= 1

