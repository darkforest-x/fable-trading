from yoyo.research_workspace.spike_goal import m1d_crypto_rank as coin


def test_config_changes_only_listed_categories():
    cfg = coin.config()
    parent = coin.li.config()
    assert cfg["priority"] == parent["priority"]
    assert cfg["dates_utc_exclusive"] == ["2026-06-01", "2026-12-01"]
    assert cfg["parent"] == coin.li.ROOT.name


def test_category_filter_preserves_listing_dates_and_reconciles_all_original_ranks():
    original = coin.li.read_input()
    selected = coin.coin_input()
    assert len(selected["names"]) == 288
    assert all(original["names"][key] == v for key, v in selected["names"].items())
    assert len(coin.evidence(coin.config(), coin.t.records())) == 12


def test_repriced_six_and_seven_entries_stay_paired():
    import json

    import pytest

    facts = coin.w.feed.archived(coin.ROOT, "okx60-accounts.json.gz")
    study = json.loads((coin.ROOT / "summary.json").read_text())
    for tag, n, net in [("prior_listed", 7, -12.62), ("held_listed", 6, -1.80)]:
        accounts = facts["record"]["accounts"]["primary"][tag]
        ids = [
            {x["event"] for x in accounts[key]["accepted"]} for key in coin.li.h.GROUPS
        ]
        assert all(group == ids[0] and len(group) == n for group in ids)
        stats = study["total"][tag]
        assert stats["all"]["win"] == 3 and not stats["pass"]
        assert stats["all"]["net"] == pytest.approx(net, abs=0.005)
