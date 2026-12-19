import pytest

from yoyo.research_workspace.spike_goal import mac_month_four_capital as m


def test_requires_same_clock_active_m4_and_weekly_horizon():
    t = m.o.millis("2026-10-14")
    deadline = m.m.pace.week_window(t)["expires"]
    good = dict(arm="V3",model="M4-A",t=t,msb=t,origin=t-m.signal.STEP*8,entry_time=t+m.o.FIVE,
                expires=deadline,side=1,reference=3,close=3,levels=[2,6,6],stop=2,target=6)
    m.verify(good,"recent")
    for change in [dict(msb=t-m.signal.STEP),dict(arm="V4.2"),dict(expires=deadline+m.o.FIVE),
                   dict(entry_time=t),dict(levels=[2,5,6])]:
        with pytest.raises(AssertionError):
            m.verify(dict(good,**change),"recent")
