import pytest

from yoyo.research_workspace.spike_goal import m1d_own_turnover as g


def test_exact_amounts_and_no_current_week():
    last = "2024-06-03"
    levels = {
        "2024-05-27": {"X": [1, "1"]},
        last: {"X": [1, "1.000000000000000001"]},
        "2024-06-10": {"X": [4, "7000"]},
    }
    v = {
        "symbol": "X",
        "week": last,
        "t": g.o.millis(last),
        "amount": levels[last]["X"][1],
    }
    assert g.pair(v, levels)["sign"] == 1
    levels["2024-06-10"]["X"][1] = "0.1"
    assert g.pair(v, levels)["sign"] == 1
    levels["2024-05-27"]["X"][1] = "2"
    assert g.pair(v, levels)["sign"] == -1
    del levels["2024-05-27"]["X"]
    assert g.pair(v, levels)["sign"] is None
    with pytest.raises(AssertionError):
        g.pair(dict(v, t=v["t"] - 1), levels)


def test_m15_rejection_and_sign_are_both_required():
    assert g.rule(100, 99, 100, -1, -1)
    assert not g.rule(99, 98, 100, 1, 1)
    assert not g.rule(101, 100, 100, 1, 1)
    for side in (1, -1):
        assert not g.rule(101, 99, 100, 0, side)
        assert not g.rule(101, 99, 100, -side, side)


def test_exact_archive_continuity_across_boundaries():
    assert g.config()["arms"][-2:] == ["rising", "falling"]
    weeks, proof = g.past()
    assert len(proof) == 3
    assert (min(weeks), max(weeks)) == ("2022-05-23", "2026-11-30")
