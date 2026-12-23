from yoyo.research_workspace.spike_goal import m1d_turnover_pool as w


def test_frozen_universe_adding_new_qualifiers_keeps_prior_origin():
    assert w.eligibility(True, 0, False) == ["original", "add_rising"]
    assert w.eligibility(False, 0, True) == ["rank82"]
    assert w.eligibility(True, 1, False) == [
        "original",
        "add_rising",
        "rank82",
        "rising60",
        "rising82",
    ]
    assert w.eligibility(False, 2, False) == [
        "add_rising",
        "rank82",
        "rising22",
        "rising82",
    ]
    assert w.eligibility(False, 0, False) == []


def test_expansion_is_disjoint_and_does_not_change_total_capital():
    cfg = w.config()
    assert cfg["risk"] == [1000, 2, 0.01, 0.75]
    assert len(set(w.a.b.j.roster(w.a.config())) | set(cfg["symbols"])) == 82


def test_pooled_cash_frequency_and_candidate_partition():
    import csv
    import json

    import pytest

    result = json.loads((w.ROOT / "summary.json").read_text())
    record = w.w.feed.archived(w.ROOT, "okx82-accounts.json.gz")["record"]
    ids = {}
    for tag in w.ARMS:
        with (w.ROOT / f"okx82-{tag}.csv").open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))[1:]
        stats = result["stats"]["annual"][tag]
        ids[tag] = {v[30] for v in rows}
        assert len(ids[tag]) == len(rows) == stats["signals"]
        net = [float(v[26]) for v in rows if v[26]]
        assert len(net) == stats["trades"] and stats["per_month"] == len(net) / 12
        assert sum(net) == pytest.approx(stats["net"])
        pos = [v for v in net if v > 0]
        loss = [-v for v in net if v < 0]
        assert len(pos) == stats["wins"]
        assert (sum(pos) / len(pos)) / (sum(loss) / len(loss)) == pytest.approx(
            stats["payoff"]
        )
        assert sum(pos) / sum(loss) == pytest.approx(stats["profit_factor"])
        for n, rec in record["accounts"].items():
            assert len(rec[tag]["all"]["accepted"]) == result["stats"][n][tag]["trades"]
    assert ids["add_rising"] == ids["original"] | ids["rising22"]
    assert ids["rising82"] == ids["rising60"] | ids["rising22"]
    assert ids["rising82"] <= ids["rank82"]
    assert not ids["original"] & ids["rising22"]
    prior = json.loads((w.pf.ROOT / "okx60-returns.json").read_text())["metrics"][
        "last_year"
    ]
    assert result["stats"]["annual"]["original"] == prior["either"]
    assert result["stats"]["annual"]["rising60"] == prior["rising"]


def test_activity_changes_are_not_a_sum_of_previously_separate_accounts():
    import csv
    import json

    filled = {}
    for k in ("original", "add_rising", "rank82"):
        with (w.ROOT / f"okx82-{k}.csv").open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))[1:]
        filled[k] = {x[30] for x in rows if x[26]}
        if k == "rank82":
            assert len({x[12][:7] for x in rows if x[26]}) == 12
            assert len([x for x in rows if x[14] == "capacity"]) == 7
            assert len([x for x in rows if not x[28]]) == 1
    assert len(filled["rank82"] - filled["original"]) == 15
    assert len(filled["original"] - filled["rank82"]) == 5
    assert len(filled["rank82"] & filled["add_rising"]) == 58
    disk = json.loads((w.ROOT / "summary.json").read_text())
    assert disk["total"]["rank82"]["matched"]["trades"] == 60
    assert disk["total"]["rank82"]["all"]["trades"] == 59
