import json

import pytest

from yoyo.research_workspace.spike_goal import mac_monday_hour as m


def test_incomplete_monday_has_no_week_range():
    src = m.source()
    assert "msg.start + 3600" in src and "V19WeekRange" not in src
    assert ".singleSide, .bothSides" in src and "advanceRetests(arm," in src
    assert 'where sym != "BTC-USDT-SWAP"' in src and "let low, high" not in src
    packet = m.h.h.mon.strip_prices(b'{"book":{"x":{"high":8,"low":1,"h":[5]}}}')
    assert json.loads(packet)["book"]["x"]=={"h":[5]}


def test_hour_cannot_rewrite_quarter_or_reactivate_an_invalid_quote():
    r = dict(t=4500000,plan_time=3600000,msb=3600000,model="M1-C",reference=2,close=2,event="a")
    later = dict(r,t=7200000)
    assert m.h.quarter.merge([later],[r])==[r]
    with pytest.raises(AssertionError):
        m.h.quarter.merge([],[dict(r,msb=4500000)])
    packet = dict(rows=[],early=[r],expanded=[later])
    assert m.h.prefix(packet,dict(packet,expanded=[]),r["t"])==1
    with pytest.raises(AssertionError):
        m.h.prefix(packet,dict(rows=[],early=[],expanded=[]),r["t"])
