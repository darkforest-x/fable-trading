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
