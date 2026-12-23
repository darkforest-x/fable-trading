from yoyo.research_workspace.spike_goal import m1d_annual_roster as a


def test_anchor_is_fixed_before_the_first_decision():
    cfg = a.config()
    tables = a.tables()
    first = tables["preceding"]["schedule"][0]
    assert first["week"] == cfg["freeze_utc"] == "2025-11-24"
    assert a.o.millis(first["week"]) < first["start"] < a.o.millis("2025-12-01")
    assert [t["windows"]["prior"] for t in tables.values()] == [
        [a.o.millis(lo), a.o.millis(hi)]
        for lo, hi in (("2025-12-01", "2026-06-01"), ("2026-06-01", "2026-12-01"))
    ]


def test_frozen_rank_does_not_admit_a_later_high_volume_name():
    week = {"late": [1, "10"], "slow": [3, "1"], "fast": [2, "2"]}
    assert a.restricted(week, {"fast", "slow", "absent"}) == {
        "fast": [1, "2"],
        "slow": [2, "1"],
    }
