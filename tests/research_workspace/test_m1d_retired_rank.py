from decimal import Decimal

from yoyo.research_workspace.spike_goal import m1d_retired_rank as rt


def test_join_local_months_rejects_gap_overlap_or_invalid_fragment():
    split = 16 * 3600 * 1000
    first = [0, split, True, "100"]
    last = [split, rt.DAY, True, "0.001"]
    assert rt.join({0: [last, first]}) == {0: "100.001"}
    for bad in (
        [],
        [last, last],
        [last, first, first],
        [first],
        [first, [split, rt.DAY, False, "0"]],
    ):
        if bad:
            assert rt.join({0: bad}) == {}


def test_week_uses_seven_complete_days_and_excludes_monday():
    end = rt.o.millis("2024-12-09")
    values = {end - i * rt.DAY: "1.25" for i in range(1, 8)}
    values[end] = "999"
    assert rt.weekly(values, end) == Decimal("8.75")
    del values[end - rt.DAY]
    assert rt.weekly(values, end) is None
