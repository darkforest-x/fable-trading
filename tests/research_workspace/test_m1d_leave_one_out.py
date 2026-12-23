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


def test_all_names_reprice_both_timeframes_including_inactive_names():
    import json

    report = json.loads((jk.ROOT / "summary.json").read_text())
    assert report["reconciled_accounts"] == 72
    for tag in jk.e.q.ARMS:
        details = jk.w.feed.archived(jk.ROOT, "okx60-" + tag + ".json.gz")
        assert len(details) == 1 + report["names_with_signals"][tag]
        for period in ("full", "latest"):
            rows = [
                v
                for v in report["results"]
                if v["arm"] == tag and v["period"] == period
            ]
            assert len(rows) == 61
            assert {v["omitted"] for v in rows} == set(jk.roster(jk.config())) | {
                "intact"
            }
            for row in rows:
                key = row["omitted"]
                source = details.get(key, details["intact"])[period]
                assert all(row[k] == v for k, v in jk.summarize(source).items())
                if key != "intact":
                    assert (row["removed_signals_54m"] > 0) == (key in details)
                    for group in jk.h.GROUPS:
                        assert key not in source[group]["symbol_net"]
            assert (
                all(v["vs_mean"] < 0 for v in rows)
                if period == "latest"
                else all(v["vs_mean"] > 0 for v in rows)
            )


def test_released_slot_and_fil_losses_are_in_native_audit():
    prior = jk.w.feed.archived(jk.ROOT, "okx60-prior20.json.gz")
    held = jk.w.feed.archived(jk.ROOT, "okx60-held20.json.gz")
    released = {
        k
        for k, d in prior.items()
        if any(x["added"] for x in d["changed_accounts"]["all"].values())
    }
    assert released == {"ADA-USDT-SWAP", "SOL-USDT-SWAP"}
    assert (
        held["intact"]["latest"]["all"]["win"],
        held["intact"]["latest"]["all"]["trades"],
    ) == (6, 9)
    loss = held["FIL-USDT-SWAP"]["latest"]["all"]
    assert loss["win"] == 4 and loss["trades"] == 7 and round(loss["net"], 2) == -5.48
