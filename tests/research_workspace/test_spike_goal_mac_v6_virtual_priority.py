import pytest

from yoyo.research_workspace.spike_goal import mac_v6_virtual_priority as priority


def ticket(event, start, end, score, payer, symbol=None):
    return dict(event=event, symbol=symbol or event, i=start, last=end, score=score, payer=payer)


def test_only_strict_score_and_other_symbol_can_replace_virtual_seat():
    rows = [ticket("v", 1, 8, 70, False), ticket("paid", 2, 9, 55, True),
            ticket("same", 3, 5, 90, True, "v"), ticket("tie", 4, 6, 70, True),
            ticket("unpaid", 5, 8, 95, False), ticket("p", 6, 12, 71, True),
            ticket("q", 7, 11, 100, True)]
    old, _ = priority.decide(priority.stream(rows), False)
    new, conflicts = priority.decide(priority.stream(rows), True)
    assert [q["status"] for q in old] == ["virtual", "funded", "symbol"]+["capacity"]*4
    assert [q["status"] for q in new] == ["virtual", "funded", "symbol", "capacity",
                                          "capacity", "funded", "capacity"]
    assert new[5]["evicted"] == "v"
    assert [v["margin"] for v in conflicts] == [0, 1]


def test_priority_uses_no_future_exit_or_profit_and_late_release_is_stale():
    rows = [ticket("a", 1, 8, 55, False), ticket("b", 1, 6, 55, False),
            ticket("c", 2, 4, 60, True), ticket("d", 4, 9, 60, True, "b"),
            ticket("e", 6, 10, 58, True, "b")]
    events = priority.stream(rows)
    decisions, _ = priority.decide(events, True)
    assert decisions[2]["evicted"] == "b"
    assert decisions[3]["status"] == "funded" and decisions[3]["evicted"] == ""
    assert decisions[4]["status"] == "symbol"
    mutated = [dict(v, last=v["last"]+20, net_r=-1e10) for v in rows]
    for data in (rows, mutated):
        prefix = [v for v in priority.stream(data) if v["time"] <= 2]
        assert priority.decide(prefix, True)[0] == decisions[:3]


def test_replacement_can_displace_a_later_payer_and_change_retained_size():
    left = dict(end=1010., orders=[dict(event="a", net=7.), dict(event="b", net=3.)])
    right = dict(end=1001., orders=[dict(event="a", net=6.), dict(event="c", net=-5.)])
    change = priority.movement(left, right)
    assert change == dict(added=["c"], removed=["b"], added_net=-5., removed_net=3.,
                          common_change=-1., added_wins=0)
    with pytest.raises(AssertionError):
        priority.movement(left, dict(right, end=1000.))
