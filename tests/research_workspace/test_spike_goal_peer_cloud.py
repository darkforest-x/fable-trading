import pytest

from yoyo.research_workspace.spike_goal import peer_cloud as w


def test_last_finished_peer_state_excludes_self_and_forgotten_votes():
    start = w.p.DAY
    step = w.o.QUARTER
    b = dict(states={"a":"++","b":"+.","c":"--"},start=0,expires=start+4*step,cutoff=start+2*step)
    def lookup(offset):
        return w.decision(b,"a",start+offset)
    assert lookup(w.o.FIVE)["clock"] is None
    assert lookup(step)==lookup(step+2*w.o.FIVE)==dict(clock=start+step,up=1,down=1,self_vote="+",peers=2)
    assert lookup(2*step)==dict(clock=start+2*step,up=0,down=1,self_vote="+",peers=2)
    for offset in (0,3*step,4*step):
        with pytest.raises(AssertionError):
            lookup(offset)
