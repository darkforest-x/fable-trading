from yoyo.research_workspace.spike_goal import m1d_turnover_december as m


def test_extension_starts_at_flat_cutoff_and_reuses_rank_overlap():
    assert m.config()["dates_utc_exclusive"] == ["2026-12-01", "2026-12-23"]
    amounts = m.weeks()
    assert sorted(amounts)[-5:] == [
        "2026-11-23",
        "2026-11-30",
        "2026-12-07",
        "2026-12-14",
        "2026-12-21",
    ]
    assert all(len(amounts[k]) == 60 for k in sorted(amounts)[-5:])
