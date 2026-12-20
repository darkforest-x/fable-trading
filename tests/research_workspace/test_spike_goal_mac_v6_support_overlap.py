import pytest

from yoyo.research_workspace.spike_goal import mac_v6_support_overlap as study


def sample():
    records = {k: dict(controls=[1, 2] if k in "ab" else []) for k in "abcd"}
    proof = {k: dict(keep=k in "ac") for k in "abcd"}
    return study.cells(records, proof)


def test_four_cells_do_not_assume_causal_and_paired_are_nested():
    assert sample() == dict(full=set("abcd"), paired=set("ab"), warm=set("ac"), both={"a"})
    with pytest.raises(ValueError):
        study.cells({"a": {}}, {"b": {}})


def test_non_nested_ledger_bridge_reverses_warm_pair_omission():
    groups = sample()
    def account(events):
        orders = [dict(event=k, net=float(ord(k)-96)) for k in sorted(events)]
        return dict(orders=orders, trades=len(orders), end=1000.+sum(v["net"] for v in orders))
    books = {k: account(ids) for k, ids in groups.items()}
    before = study.coverage.trace(books["full"], books["paired"], set("cd"))
    result = study.bridge(groups, books, before)
    assert result["full_warm"]["delta"] == -6.
    assert result["paired_both"]["direct"] == ["b"]
    assert result["warm_both"]["delta"] == -3.
    with pytest.raises(AssertionError):
        study.bridge(groups, dict(books, both=books["paired"]), before)


def test_fixed_keys_can_lose_wealth_despite_unchanged_drawdown():
    row = dict(slots=2, scale=7, insolvent=False, max_dd=.5, end=100001.)
    change = study.contrast({"k": row}, {"k": dict(row, end=100000.)})
    assert change["equal_dd"] == 1 and change["worse"] == 1
    assert change["gates"]["both"]["lost"] == ["k"]
