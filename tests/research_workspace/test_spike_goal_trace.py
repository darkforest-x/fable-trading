"""Causal stages and cancellations must be distinguishable on each side."""
import pytest

from yoyo.research_workspace.spike_goal import trace as t


def test_veto_reason_uses_two_different_closed_prices():
    for side in (1,-1):
        hour = {20:100+side, 50:100-side, "c":100}
        assert t.lost(side, {"c":100-2*side}, hour, 100) == "cloud_lost"
        hour["c"] = 100-side
        assert t.lost(side, {"c":100}, hour, 100) == "neckline_lost"
        assert t.lost(side, {"c":100-2*side}, hour, 100) == "both_lost"


def test_chain_requires_an_independent_pullback_and_review():
    def wave(*names):
        return dict(t=60000, confirmed=0, stages=[dict(t=60000+i,stage=v,reason="loss") for i,v in enumerate(names)])
    summary = t.summarize([wave("watch","cancel"),wave("watch","retest"),
                           wave("watch","retest","msb","review")])
    assert summary["stages"] == {"watch":3, "retest":2, "msb":1, "review":1}
    assert summary["terminal"] == {"watch/cancel":1, "retest/cutoff":1, "review":1}
    with pytest.raises(AssertionError):
        t.summarize([wave("watch","msb")])
    x = wave("watch","retest","msb","review")
    x["stages"][-1]["t"] -= 1
    with pytest.raises(AssertionError):
        t.summarize([x])
