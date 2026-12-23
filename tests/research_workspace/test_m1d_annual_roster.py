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


def test_universe_freeze_is_once_per_year_and_incremental_comparisons_are_disjoint():
    ranks = a.read(a.RANKS)
    old = set(a.b.j.roster(a.config()))
    initial = ranks["weekly"][a.config()["freeze_utc"]]
    assert len(ranks["weekly"]) == 54
    assert len(set(ranks["anchor"]) & old) == 35
    assert set(ranks["anchor"]) == {s for s, pair in initial.items() if pair[0] <= 60}
    for n in a.HALVES:
        q, archive = a.incremental(ranks, n)
        assert set(q["symbols"]).isdisjoint(old)
        for s, weeks in q["active_weeks"].items():
            for k in weeks:
                assert s not in archive[k]
                assert any(
                    ranks[label][k].get(s, [999])[0] <= 20
                    for label in ("weekly", "fixed")
                )
                if n == "primary":
                    assert ranks["weekly"][k][s][0] > 20
        assert all(set(v) <= set(ranks["anchor"]) for v in ranks["fixed"].values())
