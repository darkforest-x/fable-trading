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


def test_weekly_roster_precedes_signal_and_never_backfills():
    from yoyo.research_workspace.spike_goal import m1d_weekly_market as m

    book = x.read(x.RANKS)
    q = m.jobs(book)
    assert (len(book["new"]), len(q["symbols"])) == (56, 50)
    assert sum(map(len, q["active_weeks"].values())) == 148
    for b in q["schedule"]:
        for sym in set(q["symbols"]) - set(b["missing"]):
            assert book["weekly"][b["week"]][sym][0] <= 20
            assert (
                book["names"][sym] <= x.h.earlier.capacity.warm_starts(b["start"])["4H"]
            )
    assert m.merged([(1, 3), (3, 5), (9, 20), (12, 22)]) == [[1, 5], [9, 22]]
    assert m.months(x.o.millis("2026-11-01"), x.o.millis("2026-12-01")) == [
        "2026-11",
        "2026-12",
    ]


def test_local_midnight_archive_boundaries_leave_no_gap():
    from yoyo.research_workspace.spike_goal import m1d_weekly_market as m

    assert (
        m.boundary("2026-11")[1]
        == m.boundary("2026-12")[0]
        == x.o.millis("2026-12-01") - 8 * 3600000
    )
    assert m.boundary("2026-12")[1] == m.boundary("2027-01")[0]


def test_eligibility_excludes_short_history_without_changing_the_original_ranks():
    from yoyo.research_workspace.spike_goal import m1d_weekly_market as m

    saved = x.read(x.RANKS)
    q = m.jobs(saved)
    assert sum(map(len, q["warmup_exclusions"].values())) + 148 == sum(
        saved["slots"][s] for s in saved["new"]
    )
    assert [
        week
        for week, v in saved["weekly"].items()
        if v.get("TON-USDT-SWAP", [99])[0] <= 20
    ] == ["2026-05-25", "2026-06-01"]
    assert all(m.REF not in b["missing"] for b in q["schedule"])


def test_clock_cut_and_matching_horizon_use_native_half():
    from yoyo.research_workspace.spike_goal import m1d_weekly_market as m

    doc = x.read("okx288-scan.json.gz")
    packets = doc["packets"]
    parsed = m.executable(packets)
    assert not parsed["retired"][2]
    assert len(parsed["current"][2]) == 6
    assert sum(x.r.accepts(r) for r in parsed["current"][2]) == 5
    assert sum(v["decisions"] for v in packets["current"]["batches"]) == 95868
    assert sum("clipped" in b for b in packets["current"]["batches"]) == 4
    for row in parsed["current"][2]:
        assert row["t"] + x.o.FIVE == row["entry_time"] < row["expires"]


def test_membership_keeps_cohorts_disjoint():
    import pytest

    assert x.membership([], False) == []
    assert x.membership(["prior20"], True) == ["orig", "combined", "prior20"]
    assert x.membership(["prior20", "held20"], False) == [
        "new",
        "combined",
        "prior20",
        "held_new",
        "held_combined",
    ]
    with pytest.raises(AssertionError):
        x.membership(["held20"], True)


def test_native_cash_and_signals_match_every_funded_row():
    import csv
    import json

    import pytest

    summary = json.loads((x.ROOT / "summary.json").read_text())
    prior = json.loads((x.coin.ROOT / "summary.json").read_text())
    assert all(x.o.sha(x.ROOT / f) == digest for f, digest in summary["files"].items())
    doc = x.read("okx288-accounts.json.gz")
    old = x.w.feed.archived(x.coin.ROOT, "okx60-accounts.json.gz")
    record = doc["record"]["accounts"]["primary"]
    for prefix in ("", "held_"):
        base = "held_listed" if prefix else "prior_listed"
        assert record[prefix + "orig"] == old["record"]["accounts"]["primary"][base]
        assert summary["total"][prefix + "orig"] == prior["total"][base]
    assert summary["checks"]["funding_prints"] == 6766
    assert summary["checks"]["overlap"] == 2055
    counts = [(3, 7), (3, 6), (2, 4), (2, 4), (5, 11), (5, 10)]
    for tag, (wins, n) in zip(x.ARMS, counts):
        total = summary["total"][tag]
        assert not total["pass"]
        assert total["signals"] == n
        with (x.ROOT / f"okx60-{tag}.csv").open(encoding="utf-8-sig") as f:
            rows = list(csv.reader(f))[1:]
        ids = {row[30]: float(row[26]) for row in rows}
        assert ids == {a["event"]: a["net"] for a in record[tag]["all"]["accepted"]}
        assert len(ids) == n and sum(v > 0 for v in ids.values()) == wins
        assert all(row[35] == "1" and 1 <= int(row[33]) <= 20 for row in rows)
        assert sum(ids.values()) == pytest.approx(total["all"]["net"])
        for group in ("all", "matched", "random1", "random2"):
            result = total[group]
            c = result["components"]
            assert c["gross"] - c["fees"] - c["friction"] - c[
                "funding"
            ] == pytest.approx(result["net"])
            assert result["end"] == pytest.approx(1000 + result["net"])
            assert sum(
                summary["exit_audit"][tag][group]["contribution"].values()
            ) == pytest.approx(result["net"])
    assert record["new"] == record["held_new"]
