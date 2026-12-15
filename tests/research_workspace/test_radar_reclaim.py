"""Cutoff, grouping and identity tests for the retrospective M1-D comparison."""

import numpy as np
import pandas as pd
import pytest

from yoyo.research_workspace import radar_reclaim as rr


def sample(prior=(), peak=2200, close=1900):
    seq = [[1300, 2000, 1000, 1800]] * 24
    seq += [[1800, max(c, 2000) + 10, 1700, c] for c in prior]
    seq += [[1900, peak, 1700, close], [1850, 1900, 1600, 1700]]
    return np.repeat(seq, 12, axis=0)


@pytest.mark.parametrize(
    "prior,peak,close,group",
    [
        ((), 2200, 1900, "fast"),
        ((2100,), 2200, 1900, "one_prior"),
        ((2100, 2150), 2200, 1900, "accepted"),
        ((2100, 2190), 2200, 1900, "no_new_high"),
        ((2100, 2150), 2618, 1900, "equal"),
        ((2100, 2150), 2619, 1900, "extension"),
        ((2100, 2150, 2000), 2200, 2050, "not_immediate"),
    ],
)
def test_exact_boundaries(prior, peak, close, group):
    result = rr.classify(sample(prior, peak, close), 288 + 12 * len(prior))
    assert result["group"] == group
    assert result["reclaim_delay_h"] == (0 if close < 2000 else 1)


def test_old_streak_does_not_contaminate_a_later_sweep():
    x = sample([2100, 2200, 1900])
    row = rr.classify(x, 324)
    assert row["old_review"] and row["prior"] == 0 and row["group"] == "fast"
    with pytest.raises(ValueError):
        rr.classify(x[:-1], 324)
    x[-1, 3] = 2020
    assert rr.classify(x, 324)["group"] == "fast"


def test_no_future_or_identity_in_blind_view():
    fake = pd.DataFrame([dict.fromkeys(rr.MASK, i) for i in [1, 2, 3]])
    fake["trade_id"] = ["a", "b", "c"]
    fake["group"] = ["fast", "accepted", "not_immediate"]
    fake["net_r"] = [-1.0, 0.0, 1.0]
    a, _ = rr.masked(fake, 1)
    b, _ = rr.masked(fake.assign(net_r=999.0), 1)
    pd.testing.assert_frame_equal(a, b)
    assert list(a) == rr.MASK and set(a.prior) == {1, 3}
    assert rr.decisions("K S", 2).tolist() == [True, False]
    for text in ["KSX", "S", "SM"]:
        with pytest.raises(ValueError):
            rr.decisions(text, 2)


def test_policy_keeps_all_opportunities_in_denominator():
    g = pd.DataFrame(
        {
            "week": ["a", "a", "b", "c"],
            "keep": [True, False, False, True],
            "control": [1, 0, 1, 1],
            "net_r": [3, -1, 2, 2],
            "excess": [2, -1, 1, 1],
        }
    )
    result = rr.compare(g, {"seed": 1, "draws": 300}, ai=True)
    assert result["net_r"]["delta"] == pytest.approx(-0.25)
    assert result["excess"]["delta"] == 0
    assert result["net_r"]["weeks"] == 3
    assert rr.interval(g.iloc[:0], g, 1, 100) is None


def test_clock_and_rounded_bracket_visible_at_deep():
    seq = sample()[-3:]
    assert rr.at_deep(seq, 6, 1700, 2100, 1000, 1000)["room_x10"] == 18
    with pytest.raises(ValueError):
        rr.at_deep(seq, 5, 1700, 2100, 1000, 1000)


def test_early_ada_raw_vs_tick_aligned_prices():
    assert rr.same_entry(0.04989, 0.04989, 0.0499, 0.0001)
    assert not rr.same_entry(0.04988, 0.04989, 0.0499, 0.0001)
    assert not rr.same_entry(0.04989, 0.04989, 0.0500, 0.0001)
