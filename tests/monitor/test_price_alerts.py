from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from yoyo.monitor.price_alerts import PriceAlertService, install


def test_price_alert_crud_and_quote_trigger(tmp_path):
    quotes = {"ETH-USDT-SWAP": {"price": 1794.32, "high": 1796.0, "low": 1790.0}}
    sent = []

    def fake_sender(url, *, json=None, timeout=None, **kwargs):
        sent.append((url, json))

        class Resp:
            status_code = 200
            def json(self):
                return {"code": 200, "timestamp": 1}

        return Resp()

    service = PriceAlertService(tmp_path, quotes_fn=lambda: quotes, sender=fake_sender)
    app = FastAPI()
    install(app, service)
    client = TestClient(app)

    # Create a below alert (1786.52 < 1794.32)
    res = client.post("/api/price-alerts", json={"symbol": "ETH-USDT-SWAP", "target_price": 1786.52})
    assert res.status_code == 200
    body = res.json()
    alert = body["alert"]
    assert alert["symbol"] == "ETH-USDT-SWAP"
    assert alert["direction"] == "below"
    assert alert["status"] == "active"
    assert body["active_count"] == 1

    # Dragging alert line to 1805.0 flips direction to above
    patched = client.patch(f"/api/price-alerts/{alert['id']}", json={"target_price": 1805.0})
    assert patched.status_code == 200
    assert patched.json()["alert"]["direction"] == "above"
    assert patched.json()["alert"]["target_price"] == 1805.0

    # Quote below 1805 does not trigger
    assert service.evaluate_quotes() == []
    # Quote reaches 1805 -> triggers once
    quotes["ETH-USDT-SWAP"] = {"price": 1806.2, "high": 1807.0, "low": 1800.0}
    triggered = service.evaluate_quotes()
    assert len(triggered) == 1
    assert triggered[0]["status"] == "triggered"
    assert triggered[0]["triggered_price"] == 1806.2
    assert service.evaluate_quotes() == []

    # Delete alert
    deleted = client.delete(f"/api/price-alerts/{alert['id']}")
    assert deleted.status_code == 200
    assert deleted.json()["active_count"] == 0
    assert deleted.json()["items"] == []
    service.close()
