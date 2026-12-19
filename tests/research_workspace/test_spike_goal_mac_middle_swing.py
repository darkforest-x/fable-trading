import pytest

from yoyo.research_workspace.spike_goal import mac_middle_swing as test


def test_frozen_membership_rejects_late_or_mismatched_signal():
    feed = dict(tickets=[dict(event="a",time=test.o.FIVE,side=1,draw=0),
                         dict(event="a",time=100,side=1,draw=1)])
    proof = dict(signal=0,side=1,start=3,finish=4,close=4,target=5,keep=True)
    assert test.admitted(feed,{"a":proof})=={"a"}
    for update in (dict(signal=1),dict(side=-1),dict(finish=3.1)):
        with pytest.raises(AssertionError):
            test.admitted(feed,{"a":dict(proof,**update)})


def test_nonadmitted_and_nominally_shared_sources_are_distinct():
    feed = dict(tickets=[dict(event=k,time=test.o.FIVE,side=-1,draw=0) for k in ("A","H1/A")])
    proof = dict(signal=0,side=-1,start=10.,finish=8.,close=10.,target=7.,keep=False)
    assert test.admitted(feed,{"A":proof,"H1/A":dict(proof,target=8.,keep=True)})=={"H1/A"}
