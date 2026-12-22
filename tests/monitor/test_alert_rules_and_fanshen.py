from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from yoyo.monitor.alert_rules import (
    AlertRulesService,
    install as install_alert_rules,
    is_rule_allowed,
)
from yoyo.monitor.fanshen_alerts import (
    FanshenAlertService,
    compute_stoch_533,
    evaluate_closed_bar_fanshen,
    install as install_fanshen_alerts,
    is_ny_weekend,
)
from yoyo.monitor.price_alerts import PriceAlertService, install as install_price_alerts


def test_stoch_533_and_fanshen_boundary_evaluation():
    # NY Wednesday 2026-11-25 00:00 UTC -> weekday in NY is Tuesday evening (not weekend)
    t0 = 1764028800_000
    step = 3_600_000  # 1H
    assert not is_ny_weekend(t0)

    # Construct 12 confirmed 1H bars: 11 oversold bars (rawK=0 -> K=0, D=0), then 12th bar pierces
    # below lower_bound = 90.0 (low=89.0) and closes at 91.5 -> K=7.58 > D=2.53 (<20 bullish cross ✓)
    bars = [
        {"time": t0 + i * step, "open": 92.0, "high": 100.0, "low": 90.0, "close": 90.0, "volume": 100.0}
        for i in range(11)
    ] + [
        {"time": t0 + 11 * step, "open": 90.0, "high": 100.0, "low": 89.0, "close": 91.5, "volume": 100.0}
    ]
    kd = compute_stoch_533(bars)
    k_prev, d_prev = kd[-2]
    k_now, d_now = kd[-1]
    assert k_prev <= d_prev and k_now > d_now
    assert k_now < 20.0 and d_now < 20.0

    hit = evaluate_closed_bar_fanshen(
        bars,
        lower_bound=90.0,
        upper_bound=120.0,
        ready_ms=t0 - 10 * step,
        expires_ms=t0 + 50 * step,
    )
    assert hit is not None
    assert hit["side"] == "long"
    assert hit["glyph"] == "✓"
    assert hit["extreme_price"] == 89.0

    # Exact touch (low == lower_bound) must NOT qualify (strict inequality matching Pine & Swift V1.9)
    no_hit = evaluate_closed_bar_fanshen(
        bars,
        lower_bound=89.0,
        upper_bound=120.0,
        ready_ms=t0 - 10 * step,
        expires_ms=t0 + 50 * step,
    )
    assert no_hit is None

    # NY Weekend bar open must be skipped
    # 2026-11-22 12:00 UTC is Sunday morning in NY
    sunday_ms = 1763812800_000
    assert is_ny_weekend(sunday_ms)
    weekend_bars = [dict(b, time=sunday_ms - (11 - idx) * step) for idx, b in enumerate(bars)]
    assert evaluate_closed_bar_fanshen(
        weekend_bars,
        lower_bound=95.0,
        upper_bound=120.0,
        ready_ms=sunday_ms - 50 * step,
        expires_ms=sunday_ms + 50 * step,
    ) is None


def test_alert_rules_cutover_custom_alerts_and_price_pause(tmp_path):
    now = [1764050000_000]
    rules = AlertRulesService(tmp_path, clock=lambda: now[0])
    quotes = {"ETH-USDT-SWAP": {"price": 2500.0, "high": 2502.0, "low": 2498.0}}
    price_svc = PriceAlertService(tmp_path, quotes_fn=lambda: quotes, sender=lambda *a, **k: None)

    app = FastAPI()
    install_alert_rules(app, rules)
    install_price_alerts(app, price_svc)
    client = TestClient(app)

    snap = client.get("/api/alert-rules").json()
    assert snap["total_rule_count"] == 11
    assert all(r["id"] != "month_1618_reclaim" for r in snap["rules"])
    pv3_rule = next(r for r in snap["rules"] if r["id"] == "playbook_v3_retest_15m")
    assert pv3_rule["enabled"] is True
    assert pv3_rule["params"]["scope"] == "all"
    assert pv3_rule["params"]["direction"] == "both"
    fanshen_rule = next(r for r in snap["rules"] if r["id"] == "fanshen_markers")
    assert fanshen_rule["enabled"] is False
    v3_rule = next(r for r in snap["rules"] if r["id"] == "order_signal_v3")
    assert v3_rule["enabled"] is False
    assert v3_rule["params"]["signals"] == ["agg_perfect", "spa", "real"]

    # Turn off market_spike_25 -> blocked; turn it back on at t+5000 -> old bar <= t+5000 still blocked!
    off_res = client.put("/api/alert-rules/market_spike_25", json={"enabled": False})
    assert off_res.status_code == 200
    assert is_rule_allowed(tmp_path, "market_spike_25", event_ms=now[0] + 100)[0] is False

    now[0] += 5_000
    on_res = client.put("/api/alert-rules/market_spike_25", json={"enabled": True})
    assert on_res.status_code == 200
    # Pre-activation event rejected (never replays history!)
    assert is_rule_allowed(tmp_path, "market_spike_25", event_ms=now[0] - 1)[0] is False
    # Post-activation event allowed
    assert is_rule_allowed(tmp_path, "market_spike_25", event_ms=now[0] + 1)[0] is True

    # Update fanshen timeframes & boundary (retired month_1618 falls back / rejected cleanly)
    upd = client.put(
        "/api/alert-rules/fanshen_markers",
        json={"enabled": True, "params": {"timeframes": ["1H", "4H", "12H"], "boundary": "monday_hl", "scope": "watchlist"}},
    )
    assert upd.status_code == 200
    f_after = next(r for r in upd.json()["rules"] if r["id"] == "fanshen_markers")
    assert f_after["enabled"] is True
    assert f_after["params"]["timeframes"] == ["1H", "4H", "12H"]
    assert f_after["params"]["boundary"] == "monday_hl"

    # Sync watchlist & create custom single-symbol condition alert
    wl_res = client.put("/api/alert-rules/watchlist", json={"symbols": ["SOXS-USDT-SWAP", "ETH-USDT-SWAP"]})
    assert wl_res.json()["synced_count"] == 2

    created = client.post(
        "/api/alert-rules/custom",
        json={
            "kind": "fanshen",
            "target_scope": "symbol",
            "symbol": "SOXS-USDT-SWAP",
            "timeframes": ["1H", "4H"],
            "boundary": "week_1618",
            "direction": "short",
            "note": "盯 1H 红叉",
        },
    )
    assert created.status_code == 200
    cid = created.json()["created"]["id"]
    assert len(created.json()["custom_alerts"]) == 1

    # Toggle custom condition alert OFF and ON
    toggled = client.patch(f"/api/alert-rules/custom/{cid}", json={"enabled": False})
    assert toggled.status_code == 200
    assert toggled.json()["alert"]["enabled"] is False

    deleted = client.delete(f"/api/alert-rules/custom/{cid}")
    assert deleted.status_code == 200
    assert deleted.json()["custom_alerts"] == []

    # Price alert pause & resume switch
    pa = client.post("/api/price-alerts", json={"symbol": "ETH-USDT-SWAP", "target_price": 2510.0}).json()["alert"]
    paused = client.patch(f"/api/price-alerts/{pa['id']}", json={"enabled": False}).json()
    assert paused["alert"]["status"] == "paused"
    assert paused["active_count"] == 0

    # Quote crosses 2510 while paused -> must NOT trigger
    quotes["ETH-USDT-SWAP"] = {"price": 2515.0, "high": 2518.0, "low": 2505.0}
    assert price_svc.evaluate_quotes() == []

    # Re-enable -> triggers on next evaluation
    resumed = client.patch(f"/api/price-alerts/{pa['id']}", json={"enabled": True}).json()
    assert resumed["alert"]["status"] == "active"
    assert len(price_svc.evaluate_quotes()) == 1
    price_svc.close()


def test_fanshen_alert_service_end_to_end_scan_and_dedup(tmp_path, monkeypatch):
    # Target 1H bar open: NY Tuesday (after NY Monday range `end` is ready!)
    step = 3_600_000
    bar_open = 1764122400_000
    bar_close = bar_open + step
    now = [bar_close - 10_000]  # Before close when rule is armed

    monkeypatch.setattr("yoyo.monitor.fanshen_alerts.tg_credentials", lambda: ("TOKEN123", "CHAT456"))
    monkeypatch.setattr("yoyo.monitor.fanshen_alerts.bark_credentials", lambda *a, **k: "BARKKEY")

    rules = AlertRulesService(tmp_path, clock=lambda: now[0])
    rules.create_custom_alert(
        type("P", (), {
            "kind": "fanshen",
            "target_scope": "symbol",
            "symbol": "SOXS-USDT-SWAP",
            "timeframes": ["1H"],
            "boundary": "week_1618",
            "direction": "short",
            "min_turnover_musd": 0.0,
            "note": "红叉做空",
        })()
    )

    # Craft 12 confirmed 1H bars ending at `bar_open` with Stoch(5,3,3) >80 bearish cross & high > 85.0
    # 11 bars at top (rawK=100 -> K=100, D=100), 12th bar spikes high=86.0 (>85.0) and closes 83.0 -> K=91.67 < D=97.22 (>80)
    raw_bars = [
        (bar_open - (11 - idx) * step, 80.0, 84.0, 74.0, 84.0) for idx in range(11)
    ] + [
        (bar_open, 84.0, 86.0, 74.0, 83.0)
    ]

    class FakeClient:
        def clock(self):
            return now[0]

        def instruments(self):
            return [{"instId": "SOXS-USDT-SWAP", "state": "live", "instType": "SWAP", "settleCcy": "USDT"}]

        def get(self, path, params=None):
            if path == "/api/v5/market/tickers":
                return [{"instId": "SOXS-USDT-SWAP", "last": "83.0", "high24h": "86.0", "low24h": "74.0", "volCcy24h": "200000"}]
            if path == "/api/v5/market/candles":
                # OKX returns newest first
                out = []
                for t, o, h, l, c in reversed(raw_bars):
                    out.append([str(t), str(o), str(h), str(l), str(c), "100", "100", "100", "1"])
                return out
            raise AssertionError(f"unexpected path {path}")

    class FakeMondayFib:
        def __init__(self):
            import threading
            from yoyo.monitor.monday_fib import week_window
            self.lock = threading.RLock()
            self.client = FakeClient()
            self.symbols = ("SOXS-USDT-SWAP",)
            self.quotes = {}
            wk = week_window(bar_open)
            self.levels = {
                "SOXS-USDT-SWAP": {
                    "state": "ready",
                    "week": wk["week"],
                    "high": 75.0,
                    "low": 58.0,
                    "upper": 85.0,
                    "lower": 48.0,
                    "end": wk["end"],
                    "expires": wk["expires"],
                }
            }

    delivered = []

    def fake_sender(url, *, json=None, timeout=None, **kwargs):
        delivered.append((url, json))

        class Resp:
            status_code = 200
            def json(self):
                return {"ok": True, "code": 200, "timestamp": 1, "result": {"message_id": 99}}

        return Resp()

    fib = FakeMondayFib()
    svc = FanshenAlertService(tmp_path, monday_fib=fib, client=fib.client, sender=fake_sender, clock=lambda: now[0])

    # Advance clock to 4 seconds after 1H bar close
    now[0] = bar_close + 4_000
    fired = svc.scan_due()
    assert len(fired) == 1
    assert fired[0]["symbol"] == "SOXS-USDT-SWAP"
    assert fired[0]["glyph"] == "×"
    assert fired[0]["side"] == "short"
    assert len(delivered) == 2  # 1 Telegram + 1 Bark

    # Scanning again on the same closed bar must deduplicate (0 extra pushes)
    assert svc.scan_due() == []
    assert len(delivered) == 2

    # Unified trigger timeline must show the exact rule & summary
    triggers = rules.recent_triggers()
    assert len(triggers) == 1
    assert triggers[0]["symbol"] == "SOXS-USDT-SWAP"
    assert triggers[0]["timeframe"] == "1H"
    assert "红叉 ×" in triggers[0]["summary"]


def test_clear_and_delete_alert_triggers_with_watermarks(tmp_path):
    import sqlite3
    from yoyo.monitor.alert_rules import record_alert_trigger

    now = [1_796_050_000_000]
    svc = AlertRulesService(tmp_path, clock=lambda: now[0])
    app = FastAPI()
    install_alert_rules(app, svc)
    client = TestClient(app)

    # Seed trigger_log across categories and ages
    record_alert_trigger(
        tmp_path, dedup_key="f1", category="fanshen", rule_id="fanshen_markers",
        rule_title="勾叉", symbol="BTC-USDT-SWAP", timeframe="1H", direction="long",
        summary="old fanshen", event_ms=now[0] - 48 * 3_600_000,
    )
    record_alert_trigger(
        tmp_path, dedup_key="f2", category="fanshen", rule_id="fanshen_markers",
        rule_title="勾叉", symbol="ETH-USDT-SWAP", timeframe="4H", direction="short",
        summary="recent fanshen", event_ms=now[0] - 2 * 3_600_000,
    )
    record_alert_trigger(
        tmp_path, dedup_key="v3", category="order_v3", rule_id="order_signal_v3",
        rule_title="做单 V3", symbol="SOL-USDT-SWAP", timeframe="15m", direction="long",
        summary="recent v3", event_ms=now[0] - 1 * 3_600_000,
    )

    # Seed a separate spike-alerts.sqlite3 batch to verify watermark hides it without deleting source DB
    with sqlite3.connect(str(tmp_path / "spike-alerts.sqlite3")) as sdb:
        sdb.execute(
            "CREATE TABLE alerts (id INTEGER PRIMARY KEY, side TEXT, first_ms INTEGER, last_ms INTEGER, "
            "n INTEGER, symbols TEXT, all_symbols TEXT, test INTEGER DEFAULT 0)"
        )
        sdb.execute(
            "INSERT INTO alerts VALUES (1, 'lower', ?, ?, 30, '[\"BTC-USDT-SWAP\"]', NULL, 0)",
            (now[0] - 10 * 3_600_000, now[0] - 10 * 3_600_000),
        )

    assert len(client.get("/api/alert-rules").json()["recent_triggers"]) == 4

    # Keep only last 24h -> drops 48h old fanshen, keeps 3 items
    res24 = client.delete("/api/alert-rules/triggers", params={"category": "all", "keep_hours": 24}).json()
    assert len(res24["recent_triggers"]) == 3
    assert all(item["summary"] != "old fanshen" for item in res24["recent_triggers"])

    # Delete a single item (recent v3)
    v3_id = next(x["id"] for x in res24["recent_triggers"] if x["category"] == "order_v3")
    res_one = client.delete(f"/api/alert-rules/triggers/{v3_id}").json()
    assert all(x["id"] != v3_id for x in res_one["recent_triggers"])

    # Clear fanshen category only -> spike batch remains
    res_f = client.delete("/api/alert-rules/triggers", params={"category": "fanshen"}).json()
    assert [x["category"] for x in res_f["recent_triggers"]] == ["spike"]

    # Clear all -> empty, yet underlying spike-alerts.sqlite3 audit row is preserved untouched
    res_all = client.delete("/api/alert-rules/triggers", params={"category": "all"}).json()
    assert res_all["recent_triggers"] == []
    assert res_all["triggers_cleared_ms"] == now[0]
    with sqlite3.connect(str(tmp_path / "spike-alerts.sqlite3")) as sdb:
        assert sdb.execute("SELECT COUNT(*) FROM alerts").fetchone()[0] == 1

    # New trigger after clear watermark still appears normally
    now[0] += 60_000
    record_alert_trigger(
        tmp_path, dedup_key="f3", category="fanshen", rule_id="fanshen_markers",
        rule_title="勾叉", symbol="SUI-USDT-SWAP", timeframe="1H", direction="long",
        summary="fresh after clear", event_ms=now[0],
    )
    fresh = client.get("/api/alert-rules").json()["recent_triggers"]
    assert len(fresh) == 1 and fresh[0]["symbol"] == "SUI-USDT-SWAP"
