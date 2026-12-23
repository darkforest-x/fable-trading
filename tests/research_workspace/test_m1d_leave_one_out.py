from yoyo.research_workspace.spike_goal import m1d_leave_one_out as jk


def test_locked_roster_and_arms():
    cfg = jk.config()
    assert len(set(jk.roster(cfg))) == 60
    assert set(cfg["arms"]) == {"held20", "prior20"}
    assert cfg["risk"] == [1000, 2, 0.01, 0.75]
    assert not cfg["training_eligible"] and not cfg["production_eligible"]


def test_no_removed_orders_reuses_only_exact_ledger():
    paid, curve = {}, ([], [])
    assert jk.without([{"symbol": "ETH"}], "FIL", None, paid, curve)[0] is paid


def test_omit_before_capital_allocation_including_previously_skipped(monkeypatch):
    orders = [{"symbol": s} for s in ["A", "B", "C", "A"]]

    def observe(kept, prices, grid, sample_at):
        assert kept == orders[1:3]
        assert sample_at == slice(None)
        return {"sampled_equity": [1000] * 289, "trades": 2}

    monkeypatch.setattr(jk.c, "allocate", observe)
    paid, _ = jk.without(orders, "A", ([], {}, [], {}), {"trades": 1}, None)
    assert paid == {"trades": 2}
