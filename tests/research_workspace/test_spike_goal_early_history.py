from yoyo.research_workspace.spike_goal import early_history as history


def test_early_slices_end_before_development():
    a,b = history.WINDOWS.values()
    assert a[0]<a[1]==b[0]<b[1]==history.o.PERIODS["preceding"][0]


def test_preserve_both_sources_and_omissions():
    def chosen(arm,side,model):
        return history.candidate(dict(arm=arm,side=side,model=model))
    assert chosen("V4.2-both",1,"M1-C")
    assert not chosen("V4.2-both",-1,"M1-D")
    assert not chosen("V4.2",1,"M1-C")
    assert chosen("V3",-1,"M1-D")
    assert not chosen("V3",1,"M4-A")
    assert not chosen("V3",-1,"M2-D")
