import pytest

from yoyo.research_workspace.spike_goal import mac_eight_month_capital as h


def test_fresh_close_next_quote_and_original_weekly_deadline():
    at = h.o.millis("2026-12-17")
    r = dict(arm="V3",model="M2-A",t=at,side=1,msb=at,origin=at-2*h.signal.STEP,
             reference=100.,close=100.,plan_time=at-h.signal.STEP,entry_time=at+h.o.FIVE,entry=99.,
             expires=h.chain.WINDOWS["recent"][1],levels=[97.,103.,114.],stop=97.,target=114.)
    h.verify(r,"recent")
    h.verify(dict(r,model="M4-A",levels=[97.,114.,114.]),"recent")
    for change in [dict(msb=at-h.o.FIVE),dict(entry_time=at),dict(levels=[97.,106.,114.]),
                   dict(expires=at+7*h.p.DAY),dict(model="M2-D")]:
        with pytest.raises(AssertionError):
            h.verify(dict(r,**change),"recent")
