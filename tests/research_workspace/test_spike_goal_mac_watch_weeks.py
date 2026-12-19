import pytest

from yoyo.research_workspace.spike_goal import mac_watch_weeks as m


def test_draw_follows_actual_confirmation_across_new_york_week_boundary():
    def record(k,draw,t):
        return dict(event=k,draw=draw,time=t)
    # Monday 05:00 UTC is the first quote in NY. The original signal precedes it.
    t = m.o.millis("2026-12-14")+5*3600000
    base = dict(tickets=[record("old",0,t+m.o.FIVE)],alternative=[])
    broad = dict(tickets=[record("a",0,t),record("a",1,t+m.p.DAY),
                          record("a",2,t+2*m.p.DAY),record("b",0,t)],alternative=[record("a",2,t+2*m.p.DAY)])
    book = m.recover(base,broad,["D1Watch/a"])
    assert m.cal.blocks(book["tickets"])=={"2026-12-07":{"D1Watch/a"},"2026-12-14":{"old"}}
    assert [t["draw"] for t in book["tickets"]]==[0,0,1,2]
    assert book["alternative"][0]["event"]=="D1Watch/a"
    assert broad["alternative"][0]["event"]=="a"
    with pytest.raises(AssertionError):
        m.recover(base,broad,["D1Watch/missing"])
