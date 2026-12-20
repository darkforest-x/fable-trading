from datetime import datetime, timezone

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_quarter_marks as study


def utc(date):
    return int(datetime.fromisoformat(date).replace(tzinfo=timezone.utc).timestamp()*1000)


@pytest.mark.parametrize("start,end", [("2024-12-01", "2025-03-01"), ("2026-06-18", "2026-09-18")])
def test_calendar_anniversary_does_not_assume_ninety_days(start, end):
    assert study.anniversary(utc(start)) == utc(end)


@pytest.mark.parametrize("side", [1, -1])
def test_open_leg_ignores_future_exit_and_entry_funding_only(side):
    t = dict(i=1, price=100., side=side)
    order = dict(units=2., risk=4.)
    prices, rates = np.array([80., 100., 110.]), np.array([.05, .01, .001])
    v = study.mark_leg(t, dict(j=3, net=-200.), order, prices, rates, 2)
    assert v["funding"] == pytest.approx(.11*side)
    assert v["net"] == pytest.approx(9.89*side-.10)
    assert study.mark_leg(t, dict(j=4), order, prices, rates, 2) == v


def test_close_at_cut_uses_existing_receipt_once():
    leg = dict(j=1, gross=.5, fees=.01, friction=.02, funding=.03, net=.44)
    v = study.mark_leg(dict(i=0, price=10.), leg, dict(risk=10.), [10., 11.], [0., .01], 1)
    assert v["net"] == pytest.approx(2.2)
    assert v["fees"] == pytest.approx(.05)
