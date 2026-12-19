import pytest

from yoyo.research_workspace.spike_goal import mac_upper_both as x


def test_only_confirmation_and_source_label_change():
    text = x.source()
    assert text.count("confirmationMode: .bothSides")==2 and ".singleSide" not in text
    assert text.replace(".bothSides",".singleSide").replace("V4.2-both","V4.2")==x.single.source()


def test_same_cutoff_and_clip_presence_are_required_but_row_counts_can_change():
    a = dict(cutoff=100,clipped=4,decisions=9)
    b = dict(a,clipped=1,rows=[dict(arm="V4.2-both",event="V4.2-both/x")])
    x.verify(a,b)
    for k in ("clipped","cutoff","decisions"):
        with pytest.raises(AssertionError):
            x.verify(a,{u:v for u,v in b.items() if u!=k})
