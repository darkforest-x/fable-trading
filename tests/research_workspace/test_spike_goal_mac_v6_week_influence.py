from datetime import datetime, timezone

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_week_influence as study


@pytest.mark.parametrize("date,hour,prev,current", [
    ("2026-03-09", 4, "2026-03-02", "2026-03-09"),
    ("2026-11-02", 5, "2026-10-26", "2026-11-02"),
])
def test_week_uses_signal_close_in_ny_even_if_draw_and_quote_cross_week(date, hour, prev, current):
    time = int(datetime.fromisoformat(date).replace(hour=hour, tzinfo=timezone.utc).timestamp()*1000)
    tickets = [dict(event="a", draw=0, time=time), dict(event="a", draw=1, time=time+3600000),
               dict(event="a", draw=2, time=time-3600000),
               dict(event="b", draw=0, time=time+study.m.o.FIVE)]
    assert study.source_weeks(tickets, {"a", "b"}) == {prev: ["a"], current: ["b"]}
    with pytest.raises(AssertionError):
        study.source_weeks(tickets, {"unknown"})


def test_virtual_omission_can_change_fills_without_removing_any_prior_funded_orders():
    rows, tape = [], []
    for key, start, stop, paid, net in [("a", 1, 5, True, 1.), ("b", 2, 4, False, 0.),
                                        ("c", 3, 4, True, 1.), ("d", 5, 6, True, 1.)]:
        rows.append(dict(event=key, i=start, last=stop, symbol=key, payer=paid, offset=len(tape),
                         price=100., risk=2., pnl=dict(net=net, gross=net, fees=0., friction=0., funding=0.)))
        if paid:
            tape.extend([[0., .5, 1.]]*(stop-start)+[[.01*net, 0., 0.]])
    args = np.array(tape), np.arange(7), "4/8@2x7", None, None
    _, _, full = study.account(rows, *args)
    _, _, omit = study.account([rows[0], *rows[2:]], *args)
    diff = study.influence(full, omit, {"b"})
    assert diff["direct"] == diff["displaced"] == []
    assert diff["added"] == ["c"] and diff["added_net"] == pytest.approx(70.)
    assert diff["common_change"] == pytest.approx(2.45)
    assert omit["end"]-full["end"] == pytest.approx(72.45)
    assert full["orders"][0] == omit["orders"][0]
    with pytest.raises(AssertionError):
        study.influence(full, omit, {"a"})


def test_strict_limits_and_extreme_stress_are_separate():
    row = dict(end=100001., max_dd=.5, intrabar=dict(wick_dd=.501))
    assert study.qualified(row)
    assert not study.qualified(row, stress=True)
    assert not study.qualified(dict(row, end=100000.))
    assert not study.qualified(dict(row, max_dd=.501))
