import pytest

from yoyo.research_workspace.spike_goal import mac_relative_day as m


def test_vote_does_not_read_execution_and_excludes_self():
    grid = [k*m.o.FIVE for k in range(290)]
    prices = {s:[10]*288+[z,1] for s,z in zip("ABCDE",[10,9,8,10,7])}
    t = dict(time=grid[-1],i=289,side=1,symbol="A")
    query,info = m.observe(t,"ABCDE",prices,grid)
    assert info["wins"]==3 and info["others"]==4 and info["keep"]
    prices["A"][-1] = 900
    assert m.observe(t,"ABCDE",prices,grid)==(query,info)
    assert m.observe(t,"ABCD",prices,grid)[1]["keep"]
    assert not m.observe(t,"ABD",prices,grid)[1]["keep"]
    assert not m.observe(dict(t,side=-1),"ABCDE",prices,grid)[1]["keep"]
    with pytest.raises(AssertionError):
        m.observe(dict(t,i=288),"ABCDE",prices,grid)
    prices["B"][0] = float("nan")
    with pytest.raises(AssertionError):
        m.observe(t,"ABCDE",prices,grid)


def test_native_requires_strict_majority_in_the_order_direction(tmp_path):
    exe = m.build(tmp_path)
    probes = [dict(side=d,own=1.,peers=a) for a in [[1.,1.1],[1.2,1.,1.1],[.9,.8],[1.],[]]
              for d in [1,-1]]
    assert m.native.invoke(exe,probes)==[False,False,False,True,True,False,False,False,False,False]
