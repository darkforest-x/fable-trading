import pytest

from yoyo.research_workspace.spike_goal import mac_middle_omit_coin as m


def test_symbol_omission_tracks_both_controls():
    rows = [dict(event=e,symbol=s,draw=d) for e,s in [("a","X"),("b","X"),("c","Y")] for d in range(3)]
    assert m.partition(rows)=={"X":{"a","b"},"Y":{"c"}}
    with pytest.raises(AssertionError):
        m.partition([*rows,dict(event="b",symbol="Y",draw=2)])


def test_reallocation_cannot_be_measured_by_subtraction():
    before = dict(accepted=[dict(event=k,net=n) for k,n in [("x",40),("y",10),("z",-6)]],end=1044)
    after = dict(accepted=[dict(event=k,net=n) for k,n in [("y",9),("a",21)]],end=1030)
    r = m.compare(before,after,{"x","never"})
    assert r["omitted_net"]==40 and r["other_lost"]==-6 and r["resized"]==-1
    assert r["delta"]==-14 and r["omitted_fills"]==1 and r["freed"]==21
    with pytest.raises(AssertionError):
        m.compare(before,after,{"y"})


def test_untaken_removal_cannot_change_fills_and_zero_is_not_profit():
    flat = dict(accepted=[],end=1000)
    assert m.compare(flat,flat,{"missed"})["delta"]==0
    assert m.stats({"X":950,"Y":1000,"Z":1100})["profitable"]==1
