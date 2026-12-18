import shutil

import pytest

from yoyo.research_workspace.spike_goal import mac_cross_reclaim as m


def test_only_prior_observation_and_decision_close_are_sent_to_swift():
    q = m.o.QUARTER
    w = dict(ready=q,t=2*q,bottom=5,symbol="ETH",week="w")
    r = dict(model="M2-A",arm="V3",side=1,t=3*q,close=4,entry=6,symbol="ETH",week="w")
    probe = m.query(r,w)
    assert probe==m.query(dict(r,entry=2,net=99,last=33),w)
    assert set(probe)=={"ready","crossing","decision","bottom","close"}
    for diff in (dict(t=3*q),dict(ready=2*q),dict(week="v"),dict(symbol="BTC")):
        with pytest.raises(AssertionError):
            m.query(r,dict(w,**diff))


@pytest.mark.skipif(not shutil.which("swiftc"),reason="Needs Swift")
def test_swift_accepts_equality_and_rejects_simultaneous_cross(tmp_path):
    q = m.o.QUARTER
    a = dict(ready=q,crossing=2*q,decision=3*q,close=6,bottom=6)
    cases = [a,dict(a,close=5),dict(a,close=7),dict(a,crossing=3*q),dict(a,ready=2*q)]
    assert m.native.invoke(m.build(tmp_path),cases)==[True,False,True,False,False]
