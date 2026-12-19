import pytest

from yoyo.research_workspace.spike_goal import mac_reclaim_calendar as m


def test_all_draws_follow_the_signal_week_at_ny_midnight():
    boundary = m.o.millis("2026-12-14")+5*3600000
    items = [dict(event="a",draw=1,time=boundary+20*m.o.FIVE),dict(event="a",draw=0,time=boundary),
             dict(event="b",draw=0,time=boundary+m.o.FIVE),dict(event="b",draw=2,time=boundary-1)]
    assert m.blocks(items)=={"2026-12-07":{"a"},"2026-12-14":{"b"}}
    with pytest.raises(AssertionError):
        m.blocks(items[1:]+[dict(event="z",draw=2)])


def test_harmless_rounding_does_not_create_an_influence():
    got = m.describe(dict(a=.2,b=-.1,c=1.e-10))
    assert got["improved"]==got["worsened"]==1 and got["n"]==3 and got["worst"]=="b"
