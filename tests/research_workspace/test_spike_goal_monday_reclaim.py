import json

from yoyo.monitor.monday_fib import week_window
from yoyo.research_workspace.spike_goal import monday_reclaim as m


def test_monday_exact_first_and_last_quarters_including_partial_window():
    start = m.o.millis("2026-11-29")
    end = m.o.millis("2026-12-01")
    (w,cut), = m.schedule(week_window,start,end)
    assert w["week"] == "2026-11-30" and cut == end-m.o.QUARTER
    assert not list(m.schedule(week_window,w["start"],w["start"]+m.o.QUARTER))
    assert list(m.schedule(week_window,w["start"],w["start"]+2*m.o.QUARTER))[0][1] == w["start"]+m.o.QUARTER
    assert list(m.schedule(week_window,start,end+m.p.DAY))[0][1] == w["end"]


def test_weekly_level_mutations_cannot_reach_swift():
    def packet(value):
        return json.dumps(dict(book=dict(ETH=dict(low=value,high=2*value,q=[dict(low=4,high=7)]))))
    assert m.strip_prices(packet(3)) == m.strip_prices(packet(30))
    assert json.loads(m.strip_prices(packet(3)))["book"]["ETH"] == dict(q=[dict(low=4,high=7)])


def test_monday_supplement_cannot_overwrite_old_entries():
    from yoyo.research_workspace.spike_goal import monday_reclaim_capital as ledger
    import pytest

    def book(event,digest):
        return dict(instruments={"X":dict(start=0,ohlc_sha256=digest)},tickets=[dict(event=event)],alternative=[])
    assert len(ledger.joined(book("a",1),book("b",1))["tickets"])==2
    with pytest.raises(AssertionError):
        ledger.joined(book("a",1),book("a",1))
    with pytest.raises(AssertionError):
        ledger.joined(book("a",1),book("b",2))


def test_standing_account_requires_the_occupied_slot_bound():
    from yoyo.research_workspace.spike_goal import monday_reclaim_capital as ledger
    import numpy as np
    import pytest
    grid = np.arange(3)
    ref = ledger.cap.evaluate([],{}, {},grid)
    for row in ref.values():
        row["slot_cap"] = ledger.c.CAPITAL
    ledger.confirm([],{}, {},grid,ref)
    ref["matched"]["slot_cap"] += 1
    with pytest.raises(AssertionError):
        ledger.confirm([],{}, {},grid,ref)
