import pytest

from yoyo.research_workspace.spike_goal import trap


def test_trap_is_short_and_fresh_with_only_the_native_final_limit():
    prior = dict(model="M1-A")
    row = dict(model="M2-D", side=-1, plan_time=0, t=3600000, msb=3600000,
               entry_time=3900000, close=101., entry=100., stop=105., target=95., mid=98., expires=7200000, score=60)
    base = dict(batches=[dict(rows=[prior])])
    extra = dict(batches=[dict(rows=[prior, row])])
    assert trap.radar.reason(row, .002) is None
    row["levels"] = trap.radar.levels(row, row["entry"], .002)
    trap.verify(base, extra)
    row["msb"] -= 3600000
    assert trap.radar.reason(row, .002) == "stale_break"
    with pytest.raises(AssertionError):
        trap.verify(base, extra)
    row.pop("levels")
    extra["batches"][0]["rows"] = [row]
    with pytest.raises(AssertionError):
        trap.verify(base, extra)


def test_displacement_is_not_added_profit():
    from yoyo.research_workspace.spike_goal.trap_capital import changes
    before = dict(end=1020., accepted=[dict(event="old", model="M4-A", net=20)])
    new = dict(end=1012., accepted=[dict(event="trap", model="M2-D", net=10),
                                   dict(event="released", model="M1-C", net=2)])
    d = changes(before, new)
    assert d == dict(added=1, removed=["old"], released=["released"], incremental=-8., contribution=10)
