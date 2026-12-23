"""Parity tests on the exact inputs for the combined path."""

import pytest

from yoyo.research_workspace.spike_goal import m1d_held_path as s


def test_parents_seven_adjacent_windows():
    dates = [s.o.millis(v) for v in s.config()["dates_utc_exclusive"]]
    books = {**s.q.earlier(), **s.a.existing()}
    assert tuple(books) == s.NAMES
    assert len(dates) == 8
    for i, n in enumerate(s.NAMES):
        lo, hi = dates[i : i + 2]
        assert all(v[0]["window"] == [lo, hi] for v in books[n])


def test_overlap_or_reset_is_detected():
    def group(end, n=4):
        return {
            key: {
                k: {
                    "end": end,
                    "trades": n,
                    "win": n,
                    "max_dd": 0.1,
                    "components": {"net": end - 1000},
                    "monthly": range(42),
                    "six_month_windows": 37,
                }
                for k in s.h.GROUPS
            }
            for key in s.q.ARMS
        }

    sources = [{"total": group(1100)}, {"total": group(1200)}]
    s.check_totals(group(1320, 8), sources)
    for end, n in [(1300, 8), (1320, 7)]:
        with pytest.raises(AssertionError):
            s.check_totals(group(end, n), sources)
