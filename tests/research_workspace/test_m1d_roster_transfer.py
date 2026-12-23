"""Cohort attribution must never top up ranks or duplicate a symbol."""

import pytest

from yoyo.research_workspace.spike_goal import m1d_roster_transfer as g


def test_retain_rank_filter_before_partition():
    roster = g.config()["symbols"]
    assert len(roster["old"]) == 26 and len(roster["other"]) == 34
    for side, members in roster.items():
        for sym in members:
            assert g.partition(["held", "all60"], sym, roster) == []
            assert g.partition(["prior20"], sym, roster) == ["prior20", "prior_" + side]
            assert g.partition(["prior20", "held20"], sym, roster) == [
                "prior20",
                "held20",
                "prior_" + side,
                "held_" + side,
            ]


def test_no_unknown_or_duplicated_symbols():
    with pytest.raises(ValueError):
        g.partition([], "other", {"a": ["symbol"]})
    with pytest.raises(ValueError):
        g.partition(["prior20"], "both", {"old": ["both"], "other": ["both"]})
