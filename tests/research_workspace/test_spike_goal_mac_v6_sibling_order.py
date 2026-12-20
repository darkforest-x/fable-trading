import math

import pytest

from yoyo.research_workspace.spike_goal import mac_v6_sibling_order as study


@pytest.mark.parametrize("side,stop,target,second,fill,bar", [
    (1, 95., 110., 114., 101., [100., 99., 112., 107.]),
    (-1, 105., 90., 86., 99., [100., 88., 101., 93.]),
    (1, 95., 110., None, 101., [100., 99., 110., 107.]),
])
def test_sufficient_price_order_witness_is_symmetric(side, stop, target, second, fill, bar):
    flags = study.constraints(side, stop, target, second, fill, bar, True)
    assert all(flags.values())
    assert not all(study.constraints(side, stop, target, second, fill, bar, False).values())
    assert not all(study.constraints(side, stop, target, second, fill, bar[:3]+[fill], True).values())
    assert not all(study.constraints(side, stop, target, second, fill, [target]+bar[1:], True).values())


def test_no_claim_when_other_barriers_or_one_ulp_boundary_prevent_strict_separation():
    flags = study.constraints(1, 92., 108., 119., 101., [110., 92., 119., math.nextafter(101., 102.)], True)
    assert not any(flags[k] for k in ("open_before_target", "second_clear", "close_clear", "original_clear"))
    with pytest.raises(ValueError):
        study.constraints(1, 90., 104., 110., 101., [99., 100., 105., 103.], True)


def test_coverage_requires_archived_parent_not_only_a_possible_witness():
    records = {k: dict(last=6, protected_fill=100., unresolved=k != "c", alternative=k == "b") for k in "abc"}
    ledger = dict(orders=[dict(event=k, units=2., i=j) for j, k in enumerate("abc", 1)]+[dict(event="d", i=6)])
    ref = dict(parents=3, legs=3, amount=300.)
    stats = study.coverage(ledger, records, ref)
    assert stats["possible"] == 2 and stats["missing"] == ["a"] and stats["nominal"] == 100.
    assert stats["simultaneous"] == {"a": ["d"]}
    with pytest.raises(AssertionError):
        study.coverage(ledger, records, dict(ref, amount=100.))
