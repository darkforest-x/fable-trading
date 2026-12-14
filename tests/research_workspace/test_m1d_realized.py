"""Regression checks for the post-entry label and pre-entry feature boundary."""
import numpy as np
import pandas as pd
import pytest

from yoyo.research_workspace.m1d_realized import (
    category, choose, intervals, part, planned, retest, streak,
)


def test_net_room_is_not_gross_or_peak():
    assert planned(100, 105, 90) < 2
    assert planned(100, 105, 89) > 2
    minimum = (2*105 + 90*1.0002)/2.9995
    assert planned(minimum, 105, 90) == pytest.approx(2.0)


def test_extension_incompatible_with_two_r_at_inside_close():
    for high, low in [(100, 96), (.123, .116), (5000, 4600)]:
        stop = (high + .618*(high-low))*1.0015
        assert planned(high, stop, low) < 1/.618 < 2


def test_local_v3_side_cases_and_outside_review():
    assert category(True, True, True, True) == "M1-D"
    assert category(False, True, False, True) == "M1-B"
    assert category(False, False, True, True) == "M1-B"
    assert category(False, False, True, False) == "M1-D"
    assert category(False, False, False, True) == "M1-D"
    assert streak([]) == 0 and streak([False, True, True, False, True]) == 2


def test_first_block_and_later_rejection_uses_only_completed_bars():
    o, h, l, c = map(np.array, ([100,101,100], [103,102,101], [99,99,98], [101,100,99]))
    v = retest(o, h, l, c, 100, 110)
    assert v["first_reject"] == 1 and v["pullback"] == .3
    assert v["reject_wick"] == .6 and v["entry_hours"] == .25
    later = retest(np.r_[o,o], np.r_[h,h], np.r_[l,l], np.r_[c,c], 100, 110)
    assert later["first_reject"] == 0
    with pytest.raises(ValueError):
        retest(o, h, l, c, 100, 111)


def test_selection_is_early_only_with_control_adjustment():
    w = np.arange(40)
    data = pd.DataFrame(dict(split="IS", week_key=w//2, feature=w, flag_feature=w < 20,
        winner=w < 10, random_big=.1, net_r=np.where(w<10, 3., -1.), excess=.25, ctrl=.1, pair=w))
    assert choose(data, ["feature"]) == (.5, "feature", True)
    assert choose(data.assign(random_big=np.where(w < 20, .75, .1)), ["feature"]) is None
    assert choose(data.iloc[:30], ["feature"]) is None
    with pytest.raises(ValueError):
        choose(data.assign(split="OOS"), ["feature"])
    assert intervals(data, data, 42)["delta_r"] == [0., 0.]
    data.loc[0, "feature"] = np.nan
    assert sum(len(part(data, "feature", flag)) for flag in (True,False)) == 39
