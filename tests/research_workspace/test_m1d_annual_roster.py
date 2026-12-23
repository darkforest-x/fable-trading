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


def test_native_replay_retires_at_the_last_verifiable_bar():
    from yoyo.research_workspace.spike_goal import m1d_annual_scan as sc

    data = a.read(sc.SCAN)
    executed = a.mk.executable(data["packets"])
    for n, count, eligible in zip(
        executed, [106189, 10640, 2013, 1997, 4230], [10, 1, 0, 0, 0]
    ):
        batches = data["packets"][n]["batches"]
        assert sum(b["decisions"] for b in batches) == count
        assert sum("clipped" in b for b in batches) == 4
        assert len(executed[n][2]) == eligible
    ((_, planned, last, end),) = data["retired"]["XAUT-USDT-SWAP"]["truncation"]
    assert last + a.o.FIVE <= end < planned


def test_month_crossing_preserves_actual_mixed_prints():
    from types import SimpleNamespace

    import pytest

    from yoyo.research_workspace.spike_goal import m1d_annual_inputs as ai

    end = a.o.millis("2026-06-01")
    step = 3600000
    start = end - 16 * step
    v = {
        ("fees", "X", "2026-05"): ([[start, -0.001]], "may", "a"),
        ("fees", "X", "2026-06"): (
            [[end - 8 * step, 0], [end - 4 * step, 0.002], [end, 0]],
            "jun",
            "b",
        ),
    }
    result, proof = ai.stamps(SimpleNamespace(done=v), "X", start, end)
    assert len(result["prints"]) == 4 and proof["intervals"] == {8: 1, 4: 2}
    v["fees", "X", "2026-06"][0].pop(0)
    with pytest.raises(AssertionError):
        ai.stamps(SimpleNamespace(done=v), "X", start, end)


def test_all_five_scans_count_executable_before_room():
    from yoyo.research_workspace.spike_goal import m1d_annual_inputs as ai
    from yoyo.research_workspace.spike_goal import m1d_annual_scan as sc

    counts = a.scan_counts(a.read(sc.SCAN)["packets"])
    inputs = a.read(ai.INPUTS)
    assert [row["room"] for row in counts.values()] == [4, 1, 0, 0, 0]
    assert len(inputs["prior"]) == 295 and len(inputs["tail"]) == 15
    for n in a.HALVES:
        q = inputs[n]["period"]
        assert len(q["bars"]) == len(q["funding"]) == counts[n]["executable"]
        assert q["risk"] == [1000, 2, 0.01, 0.75]
        assert q["costs"] == [0.0002, 0.0005, 0.0005]
