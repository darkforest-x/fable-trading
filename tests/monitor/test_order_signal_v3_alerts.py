from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from yoyo.monitor.alert_rules import (
    AlertRulesService,
    install as install_alert_rules,
    is_rule_allowed,
)
from yoyo.monitor.order_signal_v3 import compute_order_signal_v3, resample_candles
from yoyo.monitor.order_signal_v3_alerts import (
    OrderSignalV3AlertService,
    dedup_group_for_signal,
    format_order_v3_push,
    install as install_order_v3_alerts,
    signal_matches_filter,
)


def test_signal_matching_and_dedup_group():
    # `agg` subsumes `agg_perfect`; `agg_perfect` matches only `agg_perfect`
    assert signal_matches_filter("agg_perfect", ["agg_perfect"]) is True
    assert signal_matches_filter("agg", ["agg_perfect"]) is False
    assert signal_matches_filter("agg_perfect", ["agg"]) is True
    assert signal_matches_filter("agg", ["agg"]) is True
    assert signal_matches_filter("spa", ["agg_perfect", "spa"]) is True
    assert signal_matches_filter("real", ["agg_perfect", "spa"]) is False

    # Selecting both `agg` and `agg_perfect` collapses to the same dedup bucket
    assert dedup_group_for_signal("agg_perfect") == "agg"
    assert dedup_group_for_signal("agg") == "agg"
    assert dedup_group_for_signal("spa") == "spa"
    assert dedup_group_for_signal("real") == "real"


def test_order_v3_rule_and_custom_alert_api(tmp_path):
    now = [1764050000_000]
    rules = AlertRulesService(tmp_path, clock=lambda: now[0])
    app = FastAPI()
    install_alert_rules(app, rules)
    client = TestClient(app)

    snap = client.get("/api/alert-rules").json()
    assert snap["total_rule_count"] == 11
    v3_rule = next(r for r in snap["rules"] if r["id"] == "order_signal_v3")
    assert v3_rule["enabled"] is False
    assert v3_rule["params"]["timeframes"] == ["5m", "15m"]
    assert v3_rule["params"]["signals"] == ["agg_perfect", "spa", "real"]
    assert v3_rule["params"]["scope"] == "watchlist"
    assert v3_rule["options"]["signals"] == ["agg_perfect", "agg", "spa", "real"]

    # Reject empty signals or all-market scope on global rule
    bad_sig = client.put("/api/alert-rules/order_signal_v3", json={"params": {"signals": []}})
    assert bad_sig.status_code == 400
    bad_tf = client.put("/api/alert-rules/order_signal_v3", json={"params": {"timeframes": ["1H"]}})
    assert bad_tf.status_code == 400

    # Enable rule with updated signals & timeframe -> activated_ms cutover enforced
    now[0] += 5_000
    upd = client.put(
        "/api/alert-rules/order_signal_v3",
        json={"enabled": True, "params": {"timeframes": ["15m"], "signals": ["agg_perfect", "real"], "direction": "long"}},
    )
    assert upd.status_code == 200
    v3_after = next(r for r in upd.json()["rules"] if r["id"] == "order_signal_v3")
    assert v3_after["enabled"] is True
    assert v3_after["params"]["timeframes"] == ["15m"]
    assert v3_after["params"]["signals"] == ["agg_perfect", "real"]
    assert v3_after["params"]["direction"] == "long"
    assert is_rule_allowed(tmp_path, "order_signal_v3", event_ms=now[0] - 1)[0] is False
    assert is_rule_allowed(tmp_path, "order_signal_v3", event_ms=now[0] + 1)[0] is True

    # Custom `order_v3` rejects `target_scope == "all"`
    bad_custom = client.post(
        "/api/alert-rules/custom",
        json={
            "kind": "order_v3",
            "target_scope": "all",
            "timeframes": ["5m"],
            "signals": ["agg_perfect"],
            "direction": "both",
        },
    )
    assert bad_custom.status_code == 400

    # Custom `order_v3` accepts single symbol with selected signals
    ok_custom = client.post(
        "/api/alert-rules/custom",
        json={
            "kind": "order_v3",
            "target_scope": "symbol",
            "symbol": "ETH-USDT-SWAP",
            "timeframes": ["5m", "15m"],
            "signals": ["agg_perfect", "spa"],
            "direction": "long",
            "note": "只做共振多单",
        },
    )
    assert ok_custom.status_code == 200
    created = ok_custom.json()["created"]
    assert created["kind"] == "order_v3"
    assert created["signals"] == ["agg_perfect", "spa"]
    assert "⭐聚(RR≥3)" in created["signals_label"]
    assert "SPA完美" in created["signals_label"]

    # Update signals on existing custom alert
    patched = client.patch(
        f"/api/alert-rules/custom/{created['id']}",
        json={"signals": ["real"], "timeframes": ["15m"]},
    )
    assert patched.status_code == 200
    assert patched.json()["alert"]["signals"] == ["real"]
    assert patched.json()["alert"]["timeframes"] == ["15m"]


def test_order_v3_compute_and_resample_smoke():
    # Generate 240 synthetic 5m bars (20 hours) and verify engine executes cleanly & deterministically
    t0 = 1764028800_000
    m5 = []
    px = 100.0
    for i in range(240):
        px = px + (0.15 if (i % 7) < 4 else -0.10)
        m5.append({
            "time": t0 + i * 300_000,
            "open": px - 0.05,
            "high": px + 0.25,
            "low": px - 0.25,
            "close": px,
            "volume": 1000.0 + i * 5.0,
        })
    res_5m = compute_order_signal_v3("BTC-USDT-SWAP", m5, "5m", m5_candles=m5)
    assert res_5m["bar_count"] == 240
    assert res_5m["last_bar_index"] == 239

    tuples_5m = [(b["time"] / 1000.0, b["open"], b["high"], b["low"], b["close"], b["volume"]) for b in m5]
    m15 = resample_candles(tuples_5m, 900.0)
    assert len(m15) == 80
    res_15m = compute_order_signal_v3("BTC-USDT-SWAP", m15, "15m", m5_candles=m5)
    assert res_15m["bar_count"] == 80


def test_order_v3_alert_service_scan_cutover_dedup_and_api(tmp_path, monkeypatch):
    # Target 15m boundary: 2026-11-26 00:00..00:15 UTC (aligned to both 5m and 15m close!)
    bar15_open = 1764115200_000
    bar15_close = bar15_open + 900_000
    bar5_open = bar15_close - 300_000
    now = [bar15_close - 60_000]  # Armed BEFORE bar close

    monkeypatch.setattr("yoyo.monitor.order_signal_v3_alerts.tg_credentials", lambda: ("TG_TOKEN", "TG_CHAT"))
    monkeypatch.setattr("yoyo.monitor.order_signal_v3_alerts.bark_credentials", lambda *a, **k: "BARK_KEY")

    rules = AlertRulesService(tmp_path, clock=lambda: now[0])
    rules.sync_watchlist(["BTC-USDT-SWAP", "ETH-USDT-SWAP"])
    # Enable global rule for 5m & 15m with `agg_perfect` and `spa`
    rules.update_rule(
        "order_signal_v3",
        enabled=True,
        params={"timeframes": ["5m", "15m"], "signals": ["agg_perfect", "spa"], "direction": "both"},
    )
    # Also add a custom alert for BTC selecting `agg` (to verify agg + agg_perfect dedup!)
    from yoyo.monitor.alert_rules import CreateCustomConditionPayload
    rules.create_custom_alert(
        CreateCustomConditionPayload(
            kind="order_v3",
            target_scope="symbol",
            symbol="BTC-USDT-SWAP",
            timeframes=["5m"],
            signals=["agg", "agg_perfect"],
            direction="long",
            note="大级别顺势",
        )
    )

    # Stub closed candles for BTC & ETH (210 x 5m bars -> 70 x 15m bars ending at `bar5_open`, 20 x 1H bars)
    m5_rows = [
        [str(bar5_open - (209 - idx) * 300_000), "95000", "95200", "94900", "95100", "50", "50", "50", "1"]
        for idx in range(210)
    ]
    h1_open = ((bar15_close - 3_600_000) // 3_600_000) * 3_600_000
    h1_rows = [
        [str(h1_open - (19 - idx) * 3_600_000), "94500", "95500", "94000", "95000", "500", "500", "500", "1"]
        for idx in range(20)
    ]

    class FakeClient:
        def clock(self):
            return now[0]

        def get(self, path, params=None):
            bar = (params or {}).get("bar")
            if path == "/api/v5/market/candles":
                return list(reversed(m5_rows if bar == "5m" else h1_rows))
            if path == "/api/v5/market/history-candles":
                return []
            raise AssertionError(f"unexpected {path}")

    # Stub V3 evaluator to return deterministic signals on the exact closed bar:
    # - BTC 5m: agg_perfect (long, score 16, rr 3.4)
    # - ETH 15m: spa (short) + agg (non-perfect, should be filtered out by `agg_perfect`-only global rule!)
    def fake_eval(symbol, candles, period, *, m5_candles=None, h1_candles=None):
        last_t = int(candles[-1]["time"])
        if symbol == "BTC-USDT-SWAP" and period == "5m":
            return [{
                "bar_index": len(candles) - 1,
                "time_ms": last_t,
                "direction": "long",
                "signal_kind": "agg_perfect",
                "is_perfect_rr": True,
                "score": 16,
                "rr": 3.42,
                "price": 95100.0,
                "title": "🔥聚多 16/18 ⭐完美信号",
            }]
        if symbol == "ETH-USDT-SWAP" and period == "15m":
            return [
                {
                    "bar_index": len(candles) - 1,
                    "time_ms": last_t,
                    "direction": "short",
                    "signal_kind": "spa",
                    "price": 3210.5,
                    "title": "完美做空【SPA过滤】",
                },
                {
                    "bar_index": len(candles) - 1,
                    "time_ms": last_t,
                    "direction": "long",
                    "signal_kind": "agg",
                    "is_perfect_rr": False,
                    "score": 11,
                    "rr": 1.4,
                    "price": 3210.5,
                    "title": "🔥聚多 11/18",
                },
            ]
        return []

    monkeypatch.setattr("yoyo.monitor.order_signal_v3_alerts.evaluate_latest_closed_bar", fake_eval)

    delivered = []

    def fake_sender(url, *, json=None, timeout=None, **kwargs):
        delivered.append((url, json))

        class Resp:
            status_code = 200
            def json(self):
                return {"ok": True, "code": 200, "result": {"message_id": 1}}

        return Resp()

    svc = OrderSignalV3AlertService(tmp_path, client=FakeClient(), sender=fake_sender, clock=lambda: now[0])

    # Advance to 5s after 15m close -> fires BTC 5m agg_perfect (1 push pair, NOT doubled!) and ETH 15m spa (1 push pair)
    now[0] = bar15_close + 5_000
    fired = svc.scan_due()
    assert len(fired) == 2
    by_sym = {e["symbol"]: e for e in fired}
    assert by_sym["BTC-USDT-SWAP"]["signal_kind"] == "agg_perfect"
    assert by_sym["BTC-USDT-SWAP"]["timeframe"] == "5m"
    assert by_sym["BTC-USDT-SWAP"]["rr"] == 3.42
    assert by_sym["ETH-USDT-SWAP"]["signal_kind"] == "spa"
    assert by_sym["ETH-USDT-SWAP"]["timeframe"] == "15m"
    assert len(delivered) == 4  # 2 events x (TG + Bark)

    # Custom note was included on BTC push
    btc_bark = next(p for u, p in delivered if "push" in u and "BTC" in p["title"])
    assert "大级别顺势" in btc_bark["body"]
    assert "group" not in btc_bark
    assert btc_bark["sound"] == "healthnotification"

    # Re-scanning same closed bar emits 0 duplicate events
    assert svc.scan_due() == []
    assert len(delivered) == 4

    # Unified trigger timeline recorded both under `order_v3`
    triggers = rules.recent_triggers()
    assert len(triggers) == 2
    assert all(t["category"] == "order_v3" for t in triggers)
    assert all(t["rule_id"] == "order_signal_v3" for t in triggers)

    # HTTP endpoint returns persisted events
    app = FastAPI()
    install_order_v3_alerts(app, svc)
    api = TestClient(app)
    resp = api.get("/api/order-v3-alerts").json()
    assert len(resp["items"]) == 2
    resp_15m = api.get("/api/order-v3-alerts?timeframe=15m").json()
    assert len(resp_15m["items"]) == 1
    assert resp_15m["items"][0]["symbol"] == "ETH-USDT-SWAP"

    # Forward-only check: a freshly armed service AFTER bar close must NOT fire historical bar
    tmp_path2 = tmp_path / "fresh_runtime"
    tmp_path2.mkdir()
    now_late = [bar15_close + 10_000]
    rules2 = AlertRulesService(tmp_path2, clock=lambda: now_late[0])
    rules2.sync_watchlist(["BTC-USDT-SWAP"])
    rules2.update_rule("order_signal_v3", enabled=True)  # activated_ms == bar15_close + 10_000
    svc2 = OrderSignalV3AlertService(tmp_path2, client=FakeClient(), sender=fake_sender, clock=lambda: now_late[0])
    assert svc2.scan_due() == []

    # Push formatting smoke
    t_str, b_str = format_order_v3_push(by_sym["BTC-USDT-SWAP"])
    assert "BTC" in t_str and "5m" in t_str and "RR：3.42" in b_str
