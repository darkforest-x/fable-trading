import pytest

from yoyo.research_workspace.spike_goal import mac_v6_room_grid as study


def account(end, dd=.50):
    return dict(end=end, max_dd=dd, slots=2, scale=7, insolvent=False)


def test_exact_key_pairs_and_strict_target_and_drawdown():
    before = dict(a=account(800.), b=account(700., .52), c=account(900.))
    after = dict(c=account(100000.), b=account(100001.), a=account(700., .501))
    row = study.difference(before, after)
    assert row == dict(improved=2, worse=1, higher_dd=1, lost=1, gained=1, profitable=2, passed=["b"])
    with pytest.raises(AssertionError):
        study.difference(before, dict(after, c=dict(after["c"], slots=4)))
    with pytest.raises(AssertionError):
        study.difference(before, {"a": after["a"]})


def test_audit_includes_both_locks_and_only_original_clock_post_hoc_passers():
    folds = {"a": dict(key="early")}
    new = {"a": dict(key="later"), "b": dict(key=None)}
    change = {"a": {"all": dict(passed=["pass"]), "random1": dict(passed=["control"])}}
    common = dict(floor_key="floor", peaks={"recent": dict(key="peak")})
    keys = study.wanted(folds, new, change, {"pooled": dict(all_windows=common)})
    assert set(keys) == {study.h.prior.V5, "early", "later", "pass", "floor", "peak"}


def test_fill_identity_includes_order_and_amount_but_not_dictionary_order():
    a, b = dict(event="a", risk=1.), dict(event="b", risk=2.)
    key = study.digest([a, b])
    assert key == study.digest([dict(risk=1., event="a"), b])
    assert key != study.digest([b, a]) and key != study.digest([a, dict(b, risk=2.01)])
