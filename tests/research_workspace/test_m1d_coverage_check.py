import pytest

from yoyo.research_workspace.spike_goal import m1d_coverage_check as g


def test_exact_quote_order_and_missing_week():
    assert g.order({"Z": "1.000000000000000001", "Y": "1", "A": "1"}) == ["Z", "A", "Y"]
    assert g.changes(["A", "B"], ["B", "C"]) == {"out": ["A"], "in": ["C"]}
    ts = g.o.millis("2026-10-05")
    days = {ts - i * g.w.DAY: "0.1" for i in range(1, 8)}
    assert g.t.weekly(days, ts) == g.Decimal("0.7")
    del days[ts - 4 * g.w.DAY]
    assert g.t.weekly(days, ts) is None


def test_resolve_incomplete_days_across_month_cut():
    first = g.o.millis("2026-06-30")
    split = first + 16 * 3600000
    rows = {
        ("X", "2026-06"): ({first: [first, split, True, "2"]}, {}),
        ("X", "2026-07"): ({first: [split, first + g.w.DAY, True, "1"]}, {}),
    }
    days, invalid = g.join(rows, {"names": ["X"]})
    assert not invalid and days == {"X": {first: "3"}}
    rows["X", "2026-06"][0][first][2] = False
    assert g.join(rows, {"names": ["X"]}) == (
        {"X": {}},
        [["X", "2026-06", "2026-06-30"]],
    )
    with pytest.raises(AssertionError):
        g.changes(["X"], [])
