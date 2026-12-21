"""Earlier confirmation snapshots must agree before assigning a quote."""
import pytest
from yoyo.research_workspace.spike_goal.m1b_earlier import compare_prefix, signal_fields


def test_snapshot_keeps_pre_quote_geometry_and_exact_cut():
    orig = dict(t=40, mid=3, stop=6, close=5)
    after = dict(orig, entry_time=45, entry=4, levels=[6, 3, 2], week="w", expires=80)
    assert signal_fields(after) == orig
    compare_prefix([orig, dict(t=50)], [orig], 40)
    with pytest.raises(AssertionError):
        compare_prefix([orig, dict(t=50)], [dict(orig,mid=2)], 40)
