import pytest

from yoyo.research_workspace.spike_goal import mac_five_pool as m


def test_half_end_releases_two_final_closes_but_not_a_new_hour():
    limit = m.h.WINDOWS["winter"][1]
    at = limit-m.o.QUARTER
    b = dict(expires=limit+m.p.DAY,period="winter",cutoff=at,prefix_check=at)
    assert m.five.boundary(b,False,windows=m.h.WINDOWS)==(at,limit-m.o.FIVE)
    assert m.five.boundary(b,True,windows=m.h.WINDOWS)==(at,at)
    b["period"] = "primary"
    b["expires"] = limit
    assert m.five.boundary(b,False)==(at,limit-m.o.FIVE)


def test_full_history_checks_capture_every_radar_through_clip():
    full = dict(rows=[dict(t=1),dict(t=2)],decisions=4)
    part = dict(rows=full["rows"][:1],decisions=2,evaluated=4,five_sha="a",until=1)
    assert m.check_clip(full,part)["clipped"]==1
    with pytest.raises(AssertionError):
        m.check_clip(full,dict(part,rows=[]))
    with pytest.raises(AssertionError):
        m.check_clip(full,dict(part,evaluated=3))
    assert m.full_list().replace("ranges: boxes,","ranges: Array(boxes.suffix(1)),")==m.five.source()
