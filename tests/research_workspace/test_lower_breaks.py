"""Exercise the frozen break clock, strict sweep and common excursion endpoint."""
import numpy as np
import pytest

from yoyo.research_workspace.playbook_recovery import lower_breaks as lb

LEVELS = np.array([95., 93., 100., 110.])


def bars(n=24):
    return np.column_stack([np.arange(n) * 3600, np.tile([98., 99., 97., 98., 1.], (n, 1))])


def test_prior_seed_sweep_is_not_a_future_low_or_forecast_hit():
    h = bars(32)
    h[:6, 1:5] += 6
    h[7, 3] = 94
    b = dict(ready=3600, expiry=8 * 3600, lo=100, seed_lo=100, seed_hi=108, hi=111)
    j, seed, wick, known, prior = lb.break_context(h, b)
    assert (j, known, prior) == (7, 94, "seed_only")
    assert seed == pytest.approx(95.056) and wick == pytest.approx(93.202)
    obs, bottom, _, back = lb.path_label(h[j + 1:], h[j, 4], [seed, wick, 100, 111])
    assert bottom == 97 and back is None and obs[2:].sum() == 0
    h[8, 3] = 88
    assert lb.break_context(h, b) == (j, seed, wick, known, prior)


def test_first_reclaim_terminates_low_search_but_not_continuation():
    h = bars()
    h[1, 1:5] = [98, 102, 92, 100]
    h[2, 3] = 83
    h[3, 1:5] = [97, 114, 96, 110]
    obs, bottom, arg, back = lb.path_label(h, 98, LEVELS)
    assert (bottom, arg, back) == (92, 1, 1)
    assert obs[:2] == pytest.approx([30000 / 98, 10000 / 98])
    assert obs[2:].tolist() == [1, 1, 1, 1, 1, 0]
    h[23, 1:5] = [99, 113, 96, 111]
    assert lb.path_label(h, 98, LEVELS)[0][-1] == 1


def test_drop_after_reclaim_cannot_be_an_initial_sweep():
    h = bars()
    h[0, 1:5] = [98, 105, 96, 101]
    h[1, 3] = 80
    assert lb.path_label(h, 98, LEVELS)[0][2:].sum() == 0


def test_equal_line_is_not_strict_and_no_reclaim_is_retained():
    h = bars()
    h[-1, 3] = 93
    obs, bottom, arg, back = lb.path_label(h, 98, LEVELS)
    assert (bottom, arg, back) == (93, 23, None)
    assert obs[2:].tolist() == [1, 0, 0, 0, 0, 0]
    with pytest.raises(ValueError):
        lb.path_label(h[1:], 98, LEVELS)


def test_matched_clocks_use_the_same_relative_targets():
    h = bars(120)
    keys = np.zeros((120, 3), dtype=int)
    keys[:, 1] = 2
    keys[[12, 60, 61, 91], 1] = 1
    h[12:37, 1:5] *= 2
    n, baseline = lb.clocks(h, keys, 60, LEVELS, 0, 120 * 3600)
    assert n == 2
    assert baseline == pytest.approx(lb.path_label(h[61:85], 98, LEVELS)[0])


def test_week_clustered_gain_is_observed_minus_random():
    cases = [dict(obs=[5, 2], random=[4, 2], n=1, ny_week=w) for w in (1, 1, 2)]
    cases.append(dict(obs=[0, 1], random=None, n=0, ny_week=5))
    s = lb.summarize(cases)
    assert (s["total"], s["matched"], s["weeks"]) == (4, 3, 2)
    assert (s["wick_closer"], s["seed_closer"]) == (3, 1)
    assert s["excess_wick_gain"] == 1 and s["week_interval"] == [1, 1]
