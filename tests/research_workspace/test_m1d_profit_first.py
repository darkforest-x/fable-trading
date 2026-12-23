from yoyo.research_workspace.spike_goal import m1d_profit_first as p


def test_net_priority_does_not_require_green_subperiods():
    lower = {"wins": 17, "trades": 20, "net": 10, "payoff": 1.2, "max_dd": 0.09}
    higher = dict(lower, wins=14, net=15, losing_months=4, payoff=0.8)
    assert (
        p.best(
            {
                "first": lower,
                "next": higher,
                "equal65": dict(higher, wins=13, net=50),
                "risk": dict(higher, max_dd=0.36, net=51),
                "only_rank": dict(lower, net=52),
            }
        )
        == "next"
    )
    assert p.best({"net_loss": dict(lower, net=-1)}) is None


def test_weighted_distance_is_known_at_signal_and_does_not_change_exits():
    assert p.plan(100, 105, 97, 93, True, False, 0)
    assert not p.plan(100, 105, 97, 94, True, False, 0)
    assert p.plan(100, 105, 97, 94, True, True, 2)
    assert not p.plan(100, 105, 97, 93, True, False, 1)
    assert not p.plan(100, 105, 97, 93, False, True, 2)
    assert len(p.config()["comparisons"]) == 25


def test_cash_payoff_uses_compounded_admissions():
    parts = [
        {"all": {"accepted": [{"event": "a", "net": 100}], "end": 1100}},
        {"all": {"accepted": [{"event": "b", "net": -50}], "end": 950}},
    ]
    assert round(p.amounts(parts)[1][1], 5) == -55


def test_recreate_cash_summary_across_labels_and_dates():
    import csv
    import json

    import pytest

    record = p.w.feed.archived(p.ROOT, "okx60-accounts.json.gz")["record"]
    checkpoint = json.loads((p.ROOT / "okx60-returns.json").read_text())
    choice = json.loads((p.ROOT / "okx60-selection.json").read_text())
    table = checkpoint["metrics"]
    assert (
        p.best(table["development"])
        == checkpoint["development_choice"]
        == choice["selected"]
    )
    assert table["development"] == choice["development"]
    assert p.best(table["full"]) == checkpoint["full_hindsight"]
    accounts = list(record["accounts"].values())
    for group, subset in (
        ("development", accounts[:4]),
        ("later", accounts[4:]),
        ("last_year", accounts[-2:]),
        ("last_half", accounts[-1:]),
        ("full", accounts),
    ):
        for tag, metric in table[group].items():
            cash = []
            factor = 1.0
            for row in subset:
                paid = row[tag]["all"]
                cash.extend(factor * v["net"] for v in paid["accepted"])
                factor *= paid["end"] / 1000
            assert sum(cash) == pytest.approx(metric["net"])
            assert len(cash) == metric["trades"]
            pos = [v for v in cash if v > 0]
            neg = [-v for v in cash if v < 0]
            assert len(pos) == metric["wins"]
            assert len(cash) / (len(subset) * 6) == metric["per_month"]
            if pos and neg:
                assert (sum(pos) / len(pos)) / (sum(neg) / len(neg)) == pytest.approx(
                    metric["payoff"]
                )
                assert sum(pos) / sum(neg) == pytest.approx(metric["profit_factor"])
    for k in p.EXTRA:
        with (p.ROOT / f"okx60-{k}.csv").open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))[1:]
        assert len(rows) == table["full"][k]["signals"]
        assert sum(float(v[26]) for v in rows if v[26]) == pytest.approx(
            table["full"][k]["net"]
        )
