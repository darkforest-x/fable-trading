import pytest

from yoyo.research_workspace.spike_goal import mac_v6_target_payers as study


def row(key, i, end, paid=True):
    return dict(event=key, symbol=key, i=i, last=end, payer=paid)


def ledger(order, states):
    return dict(insolvent=False, orders=[dict(event=k, i=i, net=0.) for k, i in order.items()],
                trades=len(order), status=states, end=1000., base={})


def test_only_unpaid_failures_restored():
    proof = {k: dict(keep=k in "ac") for k in "abcd"}
    assert study.retained(proof, {"a", "b"}) == {"a", "c", "d"}
    with pytest.raises(AssertionError):
        study.retained(proof, {"unknown"})


def test_virtual_occupancy_can_displace_earlier_trade_and_allow_later_trade():
    rows = [row("v", 1, 4, False), row("a", 2, 7), row("b", 3, 6), row("c", 4, 8)]
    proof = {r["event"]: dict(keep=r["payer"]) for r in rows}
    before = ledger({"a": 2, "b": 3}, dict(funded=2, capacity=1))
    after = ledger({"a": 2, "c": 4}, dict(funded=2, capacity=1, virtual=1))
    result = study.compare(rows, proof, before, after)
    assert result["added"] == ["c"] and result["removed"] == ["b"]
    assert result["switches"]["b"]["new"]["incumbents"] == ["v", "a"]
    assert result["switches"]["c"]["new"]["incumbents"] == ["a"]


def test_no_cash_to_virtual_or_hidden_extra_seat():
    with pytest.raises(AssertionError):
        study.occupancy([row("v", 1, 2, False)], ledger({"v": 1}, dict(funded=1)))
    rows = [row(k, 1, 2) for k in "abc"]
    with pytest.raises(AssertionError):
        study.occupancy(rows, ledger(dict(a=1, b=1, c=1), dict(funded=3)))


def test_symbol_conflict_precedes_capacity_and_budget_rejection_uses_no_seat():
    rows = [row("x", 1, 5), row("a", 2, 5), row("b", 2, 4), dict(row("c", 3, 5), symbol="a")]
    account = ledger({"a": 2, "b": 2}, dict(budget=1, funded=2, symbol=1))
    states = study.occupancy(rows, account)
    assert states["a"]["incumbents"] == [] and states["c"]["status"] == "symbol"
