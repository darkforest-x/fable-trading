from yoyo.research_workspace.spike_goal import mac_v6_chart as chart


def test_display_projection_never_exports_future_terms():
    doc = chart.project()
    orders = doc["orders"]
    assert all(set(t) == {"symbol", "model", "long", "time", "price", "funded"} for t in orders)
    assert all(doc["start"] <= t["time"] < doc["end"] for t in orders)
    assert len(orders) == 410 and sum(t["funded"] for t in orders) == 122
    assert len(set(t["symbol"] for t in orders)) == 26
    assert all(a["time"] <= b["time"] for a, b in zip(orders, orders[1:]))
    assert all(t["price"] > 0 for t in orders)
    assert any(t["funded"] and t["model"] == "M2-A" and t["symbol"] == "ETH-USDT-SWAP"
               and t["price"] == 1378.62 for t in orders)
