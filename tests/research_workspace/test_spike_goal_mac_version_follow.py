import pytest

from yoyo.research_workspace.spike_goal import mac_version_follow as m


def test_version_observer_ignores_current_engine_and_retires_before_query(tmp_path):
    grid = [i*m.o.FIVE for i in range(24)]
    def ticket(k,i,j,side=1,symbol="A",score=55):
        return dict(event=k,draw=0,symbol=symbol,i=i,time=grid[i],last=j,score=score,side=side,
                    price=1.,legs=[dict(j=j,exit_time=grid[j])])
    rows = [ticket("V4.2/early",2,12),ticket("V4.2-both/later",6,15,-1),
            ticket("V3/before",7,10),ticket("V3/conflict",8,11),
            ticket("V3/after",16,18),ticket("H1/V3/other",9,14,symbol="B"),
            ticket("M30/V4.2/new",10,17)]
    exe = m.same.build(tmp_path)
    got = m.replay(rows,grid,exe,True)
    assert got["V3/before"]["source"]=="V4.2/early" and got["V3/before"]["keep"]
    assert got["V3/conflict"]["source"]=="V4.2-both/later" and not got["V3/conflict"]["keep"]
    assert not got["V4.2-both/later"]["source"] and not got["H1/V3/other"]["source"]
    assert got["V3/after"]["source"]=="M30/V4.2/new"
    assert got["M30/V4.2/new"]["source"]=="V3/conflict"
    assert not m.replay(rows[:-1],grid,exe,False)["V3/after"]["source"]


def test_paid_direction_counts_only_genuine_additions():
    a,b = ("OtherVersion/H1/V3/X","OtherVersion/V4.2-both/Y")
    data = dict(accepted=[dict(event=a,net=7),dict(event=b,net=-3),dict(event="V3/old",net=10)],
                extension=dict(added=2,net=4))
    assert m.direction({a,b},data)=={"V3":dict(n=1,win=1,net=7),"V4.2":dict(n=1,win=0,net=-3)}
    with pytest.raises(AssertionError):
        m.direction({a},data)
