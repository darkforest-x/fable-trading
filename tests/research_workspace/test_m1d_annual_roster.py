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


def test_annual_cash_and_both_controls_restore_all_parent_ledgers():
    import json

    summary = json.loads((a.ROOT / "summary.json").read_text())
    assert all(a.o.sha(a.ROOT / k) == v for k, v in summary["files"].items())
    assert not any(summary["passed"].values())
    assert not summary["training_eligible"] and not summary["production_eligible"]
    record = a.read("okx288-accounts.json.gz")["record"]
    base = a.w.feed.archived(a.e.a.ROOT, "okx60-accounts.json.gz")["record"]
    weekly = a.b.read("okx288-accounts.json.gz")["record"]
    for n in a.HALVES:
        for k in a.ARMS[:2]:
            assert record["accounts"][n][k] == base["accounts"][n][k]
    for k, v in zip(a.ARMS[2:4], ("combined", "held_combined")):
        assert record["accounts"]["primary"][k] == weekly["accounts"]["primary"][v]
    for arm in a.ARMS:
        part = summary["total"][arm]
        assert part["pass"] == a.h.rule.qualify(part)
        halves = [summary["halves"][n][arm] for n in a.HALVES]
        assert all(x["pass"] == a.w.half_pass(x) for x in halves)
        for k in a.h.GROUPS:
            assert (
                abs(halves[0][k]["end"] * halves[1][k]["end"] / 1000 - part[k]["end"])
                < 1e-7
            )
            assert part[k]["win"] == sum(x[k]["win"] for x in halves)
            assert part[k]["trades"] == sum(x[k]["trades"] for x in halves)
        assert summary["exit_audit"][arm]["all"]["ambiguous_legs"] == 0


def test_native_annual_order_times_and_no_retroactive_shortlisting():
    import csv
    import json
    from datetime import datetime

    summary = json.loads((a.ROOT / "summary.json").read_text())
    docs = a.read("okx288-accounts.json.gz")
    for i, arm in enumerate(a.ARMS):
        with (a.ROOT / f"okx288-{arm}.csv").open(
            encoding="utf-8-sig", newline=""
        ) as file:
            rows = list(csv.reader(file))[1:]
        selected = {k for k, labels in docs["record"]["gates"].items() if arm in labels}
        assert selected == {v[30] for v in rows}
        stats = summary["total"][arm]["all"]
        assert len(rows) == stats["trades"] == len(selected)
        assert abs(sum(float(v[26]) for v in rows) - stats["net"]) < 1e-7
        assert sum(float(v[26]) > 0 for v in rows) == stats["win"]
        for v in rows:
            assert 1 <= int(v[33]) <= 20 and v[33] == v[36 + i // 2] and v[35] == "1"
            assert a.o.millis(v[1]) <= datetime.fromisoformat(v[5]).timestamp() * 1000
            assert (
                datetime.fromisoformat(v[12]) - datetime.fromisoformat(v[5])
            ).total_seconds() == 300
            assert float(v[11]) >= 1 and 0 < float(v[17]) <= float(v[15]) * 0.01 + 1e-9
            assert abs(float(v[22]) - sum(map(float, v[23:27]))) < 1e-7
            key = v[30]
            x = docs["subbars"][key]
            assert max(x[:3]) >= x[6] > x[5]
            if i % 2:
                assert a.e.a.held(*(x[k] for k in (0, 1, 4, 5, 6)))
            assert v[28] and v[29]
