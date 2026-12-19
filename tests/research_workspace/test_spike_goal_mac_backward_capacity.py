import pytest

from yoyo.research_workspace.spike_goal import mac_backward_capacity as m


def test_control_membership_is_by_parent_not_own_random_timestamp():
    actual = [dict(event="X",i=2),dict(event="Y",i=3)]
    groups = {"all":actual,"matched":actual[:1],"random1":[dict(event="X",i=4)],"random2":[dict(event="X",i=1)]}
    m.paired(groups)
    with pytest.raises(AssertionError):
        m.paired(dict(groups,random2=actual[1:]))
    with pytest.raises(AssertionError):
        m.paired(dict(groups,random1=actual[:1]*2))


def test_only_nonoverlapping_expiry_blocks_can_be_compounded():
    a = dict(i=2,last=6,end_i=10)
    b = dict(i=10,last=15,end_i=20)
    assert [i for i,rows in m.access.blocks([b,a])]==[10,20]
    with pytest.raises(AssertionError):
        list(m.access.blocks([a,dict(b,i=9)]))
