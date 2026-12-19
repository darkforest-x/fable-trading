import pytest

from yoyo.research_workspace.spike_goal import mac_busy_peers as m


def test_release_at_query_not_next_quote_and_same_symbol_veto(tmp_path):
    old = m.shadow.build(tmp_path)
    exe = m.build(tmp_path)
    def update(at,kind,event,symbol):
        return dict(time=at,kind=kind,event=event,symbol=symbol)
    rows = [update(1,1,"x","A"),update(1,1,"y","B"),update(1,1,"z","A"),
            update(2,0,"z","A"),update(2,2,"u","A"),update(2,2,"v","C"),
            update(3,0,"y","B"),update(3,2,"w","D")]
    ref = dict(accepted=[dict(event=k) for k in ["x","y"]])
    got = m.verify(rows,ref,old,exe)
    assert [v["keep"] for v in got.values()]==[False,True,False]
    assert got["v"]["held"]==["A","B"]
    assert m.verify(rows[:6],ref,old,exe)["v"]==got["v"]
    with pytest.raises(AssertionError):
        m.verify(rows,dict(accepted=ref["accepted"][:1]),old,exe)
