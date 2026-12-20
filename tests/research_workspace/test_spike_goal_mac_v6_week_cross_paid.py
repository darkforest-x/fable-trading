import pytest

from yoyo.research_workspace.spike_goal import mac_v6_week_cross_paid as study


def test_offer_must_be_both_a_cross_and_eligible_before_confirmation():
    base = dict(signal=100, side=1, symbol="s")
    evidence = {k: dict(base, supplement=k in "ab") for k in "abc"}
    gates = {k: dict(base, settlement=80, rate=-1 if k == "b" else 1, keep=k in "ac") for k in "abc"}
    out = study.filter_invites(evidence, gates, set("ac"))
    assert [k for k in out if out[k]["supplement"]] == ["a"]
    with pytest.raises(AssertionError):
        study.filter_invites(evidence, dict(gates, a=dict(gates["a"], settlement=100)), set("ac"))
    with pytest.raises(AssertionError):
        study.filter_invites(evidence, gates, {"a"})


def test_unranked_nonpayer_is_not_a_virtual_removal_and_all_paid_ids_are_fixed():
    def r(kept, allowed):
        return dict(funding=dict(keep=kept), choice=dict(allowed=allowed))
    extra = dict(a=r(True, True), b=r(True, False))
    before = dict(proof=dict(extra, c=r(False, True), d=r(False, False)),
                  ranked=8, added_ranked=2, eligible=4, added_paid=1)
    after = dict(before, proof=extra, ranked=7, added_ranked=1)
    assert study.same_supply(before, after) == ["c"]
    with pytest.raises(AssertionError):
        study.same_supply(before, dict(after, proof=dict(x=extra["a"], b=extra["b"])))
