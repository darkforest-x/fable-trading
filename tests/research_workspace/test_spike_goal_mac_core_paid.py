import pytest

from yoyo.research_workspace.spike_goal import mac_core_paid as m


def test_attribution_reconciles_terms_waiting_displacement_and_resizing():
    original,full = dict(end=1040.),dict(end=1035.)
    waiting = dict(end=1020.,accepted=[dict(event="a",net=30.),dict(event="b",net=-10.)])
    extras = dict(n=1,net=2.)
    paid = dict(end=993.,accepted=[dict(event="b",net=-9.),dict(event="c",net=2.)],
                status={"a":"busy","b":"flat","c":"second"},outside=extras)
    row = m.bridge(original,full,waiting,paid,{"a","b"})
    assert (row["representation"],row["wait"],row["outside"]["delta"],row["total"])==(-5.,-15.,-27.,-47.)
    assert row["outside"]["resized"]==1. and row["outside"]["lost"]==30.
    with pytest.raises(AssertionError):
        m.bridge(original,full,waiting,paid,{"a","b","c"})
