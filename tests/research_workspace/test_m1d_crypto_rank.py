from yoyo.research_workspace.spike_goal import m1d_crypto_rank as coin


def test_config_changes_only_listed_categories():
    cfg = coin.config()
    parent = coin.li.config()
    assert cfg["priority"] == parent["priority"]
    assert cfg["dates_utc_exclusive"] == ["2026-06-01", "2026-12-01"]
    assert cfg["parent"] == coin.li.ROOT.name
