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
