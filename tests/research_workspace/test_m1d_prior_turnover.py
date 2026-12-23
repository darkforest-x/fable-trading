"""Independent clock, roster, and accounting tests for the M1-D weekly rank."""

import pytest

from yoyo.research_workspace.spike_goal import m1d_prior_turnover as w


def test_rank_uses_only_the_preceding_seven_closed_utc_days():
    day = w.DAY
    monday = w.o.millis("2025-06-02")

    def row(v):
        return {monday - j * day: str(v) for j in range(1, 8)}

    x = {"YY": row("1.00000000000000001"), "AA": row(1), "BB": row(1), "NEW": row(8)}
    del x["NEW"][monday - 7 * day]
    got = w.ranked(x, "2025-06-02")
    assert list(got) == ["YY", "AA", "BB"] and got["YY"][0] == 1
    x["AA"][monday] = "999999999.123"
    x["YY"][monday + day] = "1"
    assert w.ranked(x, "2025-06-02") == got
    del x["AA"][monday - 3 * day]
    with pytest.raises(ValueError, match="Incomplete"):
        w.ranked(x, "2025-06-02")


def test_rank_excludes_incomplete_and_never_rescues_an_invalid_rejection():
    assert w.allow(101, 99, 101, 20)
    assert not any(w.allow(101, 99, 101, i) for i in (0, 21))
    assert not w.allow(101, 101, 101, 1)
    assert not w.allow(100, 99, 101, 1)


def test_week_must_be_a_monday():
    with pytest.raises(AssertionError):
        w.ranked({}, "2025-06-03")


def test_history_and_calendar_are_locked_before_scoring():
    cfg = w.feed.config()
    assert set(cfg["old"]).isdisjoint(cfg["other"])
    assert (len(cfg["old"]), len(cfg["other"])) == (26, 34)
    rec = w.feed.existing()
    assert tuple(rec) == w.NAMES
    for n, a, z in zip(
        w.NAMES, cfg["dates_utc_exclusive"], cfg["dates_utc_exclusive"][1:]
    ):
        left, right = rec[n]
        assert left[0]["window"] == [w.o.millis(a), w.o.millis(z)]
        if n == "primary":
            assert right is None
        else:
            assert right[0]["window"] == left[0]["window"]


def test_annual_half_threshold_is_strict_and_checks_controls():
    def sample(win, n=20, matched=1001):
        return w.half_pass(
            {
                "all": {"win": win, "trades": n, "net": 5, "max_dd": 0.35},
                "matched": {"end": matched},
                "random1": {"end": 1002},
                "random2": {"end": 998},
            }
        )

    assert sample(14)
    assert not sample(13)
    assert not sample(7, 7)
    assert not sample(19, 20, 1000)
