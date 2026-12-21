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


def test_draws_do_not_change_decision_or_replace_missing_pairs():
    from yoyo.research_workspace.spike_goal.m1b_earlier_receipts import attribute
    s = dict(event="e", model="M1-B", symbol="Y", side=-1, arm="V3", week="w",
             close=100, stop=102, mid=98, target=94, levels=[102,98,94],
             plan_time=0, t=300000, entry_time=600000, entry=99)
    leg = dict(gross=.2, fees=.02, friction=.01, funding=-.01, net=.18)
    t = dict(s, time=600000, price=99, targets=[98,94], risk=3, net_r=.18,
             i=2, end_i=5, legs=[leg,leg], matches=1)
    controls = {0:t, 1:dict(t,i=11,end_i=14)}
    result = attribute(s, controls)
    assert result["covers"] and result["edge"] is None
    assert result["net"] == pytest.approx(.18*3/99)
    paired = {**controls, 0:dict(t,matches=2), 2:dict(t,i=22,end_i=25)}
    assert attribute(s,paired)["edge"] == 0
    with pytest.raises(AssertionError):
        attribute(s,paired | {1:dict(t,end_i=8)})
