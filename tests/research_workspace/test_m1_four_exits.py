"""Check that exit optimization isolates one term and leaves entry clocks alone."""

import numpy as np

from yoyo.research_workspace.spike_goal import m1_four_exits as x


def test_vectorbt_vs_unequal_cash_flows():
    raw = np.array([[-1.1, -1.2], [0.55, -0.04], [0.4, 1.2]])
    version, result = x.split_grid(raw, [0.5, 0.25, 0.75])
    assert version
    np.testing.assert_allclose(result[:, 1], [-1.175, 0.1075, 1.0])
    np.testing.assert_allclose(result[:, 2], [-1.125, 0.4025, 0.6])


def test_locked_steps_and_keep_frequency():
    q, _ = x.u.config()

    def score(plan):
        active = sum(v[0] != 0.5 for v in plan.values())
        return {
            "net": sum(v[0] + v[2] + int(v[1] == "entry") for v in plan.values()),
            "win_rate": 0.7 if not active else 0.61,
            "counts": dict.fromkeys("ABCD", 15),
            "trades": 50 if any(v[0] == 0.9 for v in plan.values()) else 80,
            "max_dd": 0.1,
            "payoff": 0.81,
        }

    lock, records = x.routes(q, score)
    assert all(s == (0.75, "entry", 1.0) for s in lock["family"].values())
    assert lock["common"] == lock["family"]
    assert all(s == (0.5, "entry", 1.0) for s in lock["win65"].values())
    assert len([r for r in records if r["chosen"]]) == 36
    assert not any(r["chosen"] and not r["eligible"] for r in records)


def test_rank_prefers_fee_net_not_raw_win_rate():
    stats = {
        "old": {
            "net": 5,
            "win_rate": 0.68,
            "trades": 90,
            "payoff": 0.7,
            "eligible": True,
        },
        "new": {
            "net": 10,
            "win_rate": 0.65,
            "trades": 95,
            "payoff": 0.8,
            "eligible": True,
        },
    }
    assert x.rank(stats, False) == "new" and x.rank(stats, True) == "old"


def test_stress_is_whole_parent_and_reweighted():
    t = {"event": "a", "draw": 0, "price": 100, "i": 1, "last": 15, "net_r": 0.5}
    key = ("fee", 0, "a", 0)
    main = ([{"j": 2, "net": 1.0}, {"j": 4, "net": 0.0}], [0.25])
    alt = ([{"j": 3, "net": -1.0}, {"j": 5, "net": 0.5}], [0.125])
    table = ("version", {key: main}, {key: alt})
    trial = x.weighted(t, (0.25, "fee", 0), table, [0.25], True)
    assert trial["net_r"] == 0.125 and trial["last"] == 5
    assert trial["legs"][0]["j"] == 3 and trial["legs"][1]["j"] == 5
    assert t["last"] == 15 and "weight" not in alt[0][0]
