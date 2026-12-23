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
