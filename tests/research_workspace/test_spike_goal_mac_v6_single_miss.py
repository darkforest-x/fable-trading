import pytest

from yoyo.research_workspace.spike_goal import mac_v6_single_miss as study


def account(end, max_dd, *, insolvent=False, wick_dd=None, orders=()):
    result = dict(end=end, max_dd=max_dd, insolvent=insolvent, orders=list(orders))
    if wick_dd is not None:
        result["intrabar"] = {"wick_dd": wick_dd}
    return result


def order(event, net):
    return dict(event=event, net=net)


def test_critical_requires_a_strictly_passing_base_and_failing_omission():
    base = account(100_001.0, 0.50)
    assert study.critical(base, account(100_000.0, 0.10))
    assert study.critical(base, account(100_001.0, 0.501))
    assert study.critical(base, account(100_001.0, 0.10, insolvent=True))

    assert not study.critical(account(100_000.0, 0.10), account(90_000.0, 0.60))
    assert not study.critical(account(100_001.0, 0.501), account(90_000.0, 0.60))
    assert not study.critical(account(100_001.0, 0.50, insolvent=True), account(90_000.0, 0.60))


def test_critical_stress_uses_wick_drawdown_and_allows_insolvent_omission_without_intrabar():
    base = account(100_001.0, 0.10, wick_dd=0.5009)
    omitted = account(150_000.0, 0.10, wick_dd=0.501)

    assert not study.critical(base, omitted)
    assert study.critical(base, omitted, stress=True)
    assert study.critical(base, account(0.0, 0.0, insolvent=True), stress=True)


def test_split_effect_reconciles_direct_displacement_addition_and_common_changes():
    base = account(100.0, 0.10, orders=[
        order("common", 8.0),
        order("drop", 4.0),
        order("displaced", -3.0),
        order("steady", 10.0),
    ])
    changed = account(102.0, 0.10, orders=[
        order("added", 2.0),
        order("steady", 10.0),
        order("common", 9.0),
    ])

    result = study.split_effect(base, changed, "drop")

    assert result["direct"] == ["drop"]
    assert result["direct_net"] == pytest.approx(4.0)
    assert set(result["displaced"]) == {"displaced"}
    assert result["displaced_net"] == pytest.approx(-3.0)
    assert result["added"] == ["added"]
    assert result["added_net"] == pytest.approx(2.0)
    assert result["common_change"] == pytest.approx(1.0)
    net_change = (-result["direct_net"] - result["displaced_net"] +
                  result["added_net"] + result["common_change"])
    assert net_change == pytest.approx(changed["end"] - base["end"])


def test_split_effect_accepts_an_unfunded_omission_with_no_account_change():
    base = account(100.0, 0.10, orders=[order("funded", 3.0)])
    changed = account(100.0, 0.10, orders=[order("funded", 3.0)])

    result = study.split_effect(base, changed, "unfunded")

    assert result == dict(direct=[], direct_net=0.0, displaced=[], displaced_net=0.0,
                          added=[], added_net=0.0, common_change=0.0)


@pytest.mark.parametrize("side", ["base", "changed"])
def test_split_effect_rejects_duplicate_event_ids(side):
    base = account(100.0, 0.10, orders=[order("drop", 1.0), order("keep", 2.0)])
    changed = account(99.0, 0.10, orders=[order("keep", 2.0)])
    # A silent dictionary overwrite would still reconcile the end-equity delta.
    if side == "base":
        base = account(100.0, 0.10, orders=[order("drop", 1.0), order("keep", 2.0),
                                            order("keep", 2.0)])
    else:
        changed = account(99.0, 0.10, orders=[order("keep", 2.0), order("keep", 2.0)])

    with pytest.raises((ValueError, AssertionError)):
        study.split_effect(base, changed, "drop")


def test_split_effect_rejects_a_new_ledger_that_still_contains_the_removed_event():
    base = account(100.0, 0.10, orders=[order("drop", 1.0), order("keep", 2.0)])
    changed = account(100.0, 0.10, orders=[order("drop", 1.0), order("keep", 2.0)])

    with pytest.raises((ValueError, AssertionError)):
        study.split_effect(base, changed, "drop")


def test_split_effect_rejects_changes_when_the_omitted_event_was_not_funded():
    base = account(100.0, 0.10, orders=[order("funded", 3.0)])
    changed = account(101.0, 0.10, orders=[order("funded", 3.0), order("other", 1.0)])

    with pytest.raises((ValueError, AssertionError)):
        study.split_effect(base, changed, "unfunded")


def test_split_effect_rejects_an_unbalanced_end_equity_delta():
    base = account(100.0, 0.10, orders=[order("drop", 1.0), order("keep", 2.0)])
    changed = account(104.0, 0.10, orders=[order("keep", 2.0)])

    with pytest.raises((ValueError, AssertionError)):
        study.split_effect(base, changed, "drop")
