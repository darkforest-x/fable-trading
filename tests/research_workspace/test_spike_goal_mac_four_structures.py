import pytest
from yoyo.research_workspace.spike_goal import mac_four_structures as f


def test_local_dual_is_never_a_four_hour_control():
    fixed = dict(arm="V3",model="M2-A",entry=105)
    prior = dict(feed_sha="sha",period="winter",rows=[dict(arm="V4.2-both",entry=88),fixed])
    new = dict(prior,rows=[fixed,dict(arm="V4.2-both",entry=120),dict(arm="V4.2",entry=125)])
    assert f.verify([prior],[new])==1
    with pytest.raises(AssertionError):
        f.verify([prior],[dict(new,rows=[dict(fixed,entry=106)])])
    with pytest.raises(AssertionError):
        f.verify([prior],[dict(new,feed_sha="foreign")])


def test_bridge_has_native_4h_and_closed_quarter_retests():
    source = f.four.source()
    assert "rangePeriod: .h4" in source and "step == 14400" in source
    assert ".singleSide, .bothSides" in source and "advanceRetests(" in source
