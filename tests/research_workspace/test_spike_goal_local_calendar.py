import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import local_calendar as cal


def test_partial_months_and_year_change():
    days = list(map(cal.o.millis,("2025-12-18","2026-01-01","2026-02-01","2026-02-07")))
    assert list(cal.months(days[0],days[-1]))==list(zip(days,days[1:]))
    assert cal.DAY[1]-cal.DAY[0]==288*cal.o.FIVE


def test_positions_survive_at_the_shared_boundary():
    t = np.array([1,2,3,4])
    equity = [1000,920,1050,1035]
    first,second = [cal.segment(t,equity,i,j) for i,j in ((1,2),(2,4))]
    assert first["change"]+second["change"]==35
    assert (1+first["growth"])*(1+second["growth"])==pytest.approx(1.035)
    with pytest.raises(AssertionError):
        cal.segment(t,equity,1,2.5)


def test_overlapping_candidates_can_have_different_occupancy():
    a = dict(events=["a","b"],funded=["a"])
    b = dict(events=["a","b"],funded=["b"])
    diff = cal.overlap(a,b)
    assert diff["events"]["common"]==2
    assert diff["funded"]==dict(common=0,left_only=["a"],right_only=["b"])
