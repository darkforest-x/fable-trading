from yoyo.research_workspace.spike_goal import m1d_weekly_entry as x


def test_eligible_competitors_preserve_exact_amounts_and_order():
    values = {"w": {"B": "3.000000000001", "A": "3", "D": "2"}}
    quotes = x.rank_weeks(values, {"w": {"C": "3", "D": "2.0"}}, {"B"})
    assert quotes["w"] == {
        "B": [1, "3.000000000001"],
        "A": [2, "3"],
        "C": [3, "3"],
        "D": [4, "2"],
    }


def test_parent_terms_do_not_change():
    assert x.config()["risk"] == [1000, 2, 0.01, 0.75]
    assert x.config()["dates_utc_exclusive"] == ["2026-06-01", "2026-12-01"]
    assert len({b["week"] for b in x.template()["schedule"]}) == 28
