import pytest

from yoyo.research_workspace.spike_goal import mac_v6_week_cross_grid as study


def invite():
    proof = {k: dict(choice=dict(allowed=k != "z"), funding=dict(keep=k != "y", signal=i))
             for i, k in enumerate("xyz", 5)}
    return dict(proof=proof, route=dict(added=list(proof)), ranked=4, eligible=2,
                added_ranked=2, added_paid=1)


def test_keep_virtual_additions_and_original_virtuals_and_reject_ranked_out_funders():
    base = dict(a=dict(payer=True), b=dict(payer=False))
    assert study.supply(base, invite()) == (set("abxy"), set("ax"))
    with pytest.raises(AssertionError):
        study.supply(base, dict(invite(), added_paid=2))
    with pytest.raises(AssertionError):
        study.supply(base, dict(invite(), route=dict(added=["x", "y"])))


def test_earliest_confirmation_includes_added_sources_before_the_old_start():
    original = {"old": dict(signal=11)}
    signals = study.confirmations(original, invite())["proof"]
    assert min(v["signal"] for v in signals.values()) == 5
    assert set(original) == {"old"} and set(signals) == {"old", "x", "y", "z"}
    with pytest.raises(AssertionError):
        study.confirmations({"y": dict(signal=10)}, invite())
