"""Check the first target cover and the diagnostic upper bound."""

from yoyo.research_workspace.spike_goal import m1_four_capture as y


def test_cover_only_requires_known_geometry():
    for side in [1, -1]:
        entry = {
            "side": side,
            "price": 100,
            "stop": 100 - 5 * side,
            "targets": [100 + side * 5, 100 + side * 10],
            "symbol": "ETH-USDT-SWAP",
        }
        assert y.cover(entry, "stop", [0.1, 0.5, 0.6, 0.9]) == 0.6
        assert y.cover(entry, "entry", [0.1, 0.5, 0.6, 0.9]) == 0.1
        assert y.cover(entry, "fee", [0.1, 0.5, 0.6, 0.9]) == 0.1
        entry["targets"][0] = 100 + side * 0.001
        assert y.cover(entry, "fee", [0.1, 0.5, 0.6, 0.9]) == 0.9


def test_upper_is_strict_and_parent_based():
    assert (
        y.ceiling(
            [[{"net": a}, {"net": b}] for a, b in [(0, -1), (-1, -1), (0, 1), (1, 1)]]
        )
        == 2
    )


def test_choose_profit_and_hit_rate_separately():
    sample = {
        "net": 50,
        "trades": 100,
        "win_rate": 0.60,
        "payoff": 1.2,
        "max_dd": 0.1,
        "families": 4,
    }
    table = {
        "a": sample,
        "b": dict(sample, net=80, win_rate=0.51),
        "c": dict(sample, net=-2, win_rate=0.69),
    }
    assert y.pick(table) == {"net": "b", "hit": "a", "gate": "at60"}
    table["d"] = dict(sample, net=5, win_rate=0.66)
    assert y.pick(table)["hit"] == "d"
