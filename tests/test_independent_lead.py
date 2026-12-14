"""Guard the independent-launch census, causal percentile and control clocks."""

import numpy as np
import pandas as pd
import pytest

from yoyo.research_workspace.independent_lead import (
    H,
    census,
    decisions,
    flagged,
    forward,
    market,
    matches,
    refractory,
    required,
    sample,
    trailing_count,
)


def panel(n=320):
    ix = pd.Index(np.arange(n) * H, name="decision_ms")
    b = pd.DataFrame(
        {"close": 100.0, "high": 100.5, "low": 99.0, "turnover": 100.0}, index=ix
    )
    b.iloc[240, b.columns.get_loc("high")] = 105.0
    b.iloc[247:250, b.columns.get_loc("turnover")] = 300.0
    b.iloc[250] = [102.0, 102.5, 100.0, 900.0]
    b.iloc[253] = [106.0, 107.0, 103.0, 100.0]
    b.iloc[258] = [111.0, 112.0, 104.0, 100.0]
    b.iloc[259] = [113.0, 114.0, 110.0, 120.0]
    m = pd.DataFrame(
        {"median_day": 0.0, "median_three": 0.0, "breadth": 0.08, "active": 250},
        index=ix,
    )
    return b, m


def test_tied_ranks_and_fixed_decile():
    s = pd.Series([1.0] * 152 + [2.0] * 17)
    assert trailing_count(s).iloc[-1] == 152
    assert trailing_count(s).iloc[:-1].isna().all()
    assert flagged(pd.DataFrame({"pre_count": [151, 152, np.nan]}), "pre").tolist() == [
        False,
        True,
        False,
    ]


def test_closed_windows_and_future_mutation():
    b, m = panel()
    d = decisions(b, m)
    x = d.iloc[250]
    assert x.pre == 3 and x.pulse == 9 and x.relative == pytest.approx(0.02)
    assert x.setup and x.pre_count == 168
    b.iloc[251:] = [160.0, 180.0, 101.0, 99999.0]
    m.iloc[251:, :3] = 0.85
    pd.testing.assert_frame_equal(d.iloc[:251], decisions(b, m).iloc[:251])
    b.iloc[250, b.columns.get_loc("turnover")] = 1
    assert decisions(b, m).pre.iloc[250] == 3
    with pytest.raises(ValueError):
        decisions(b.drop(b.index[3]), m)


def test_separate_census_and_leads():
    b, m = panel()
    d = decisions(b, m)
    assert np.flatnonzero(d.launch).tolist() == [258]
    a = census(d, 200 * H, 310 * H)
    assert a.common.tolist() == [True] and a.pre_lead.tolist() == [8]
    info = forward(b, d, np.array([250]))
    assert info["target"][0] and info["high_move"][0] == pytest.approx(114 / 102 - 1)
    assert info["break_lead"][0] == 3 and info["lead"][0] == 8
    assert not forward(b, d, np.array([258]))["target"][0]
    with pytest.raises(ValueError):
        forward(b, d, np.array([295]))
    d["setup"] = False
    assert len(census(d, 200 * H, 310 * H)) == 1


def test_peer_gates_and_cooldown():
    b, m = panel()
    m.loc[250 * H, "breadth"] = 0.101
    m.loc[258 * H :, "median_day"] = 0.021
    d = decisions(b, m)
    assert not d.setup.any() and not d.launch.any()
    assert np.flatnonzero(refractory(np.ones(52, dtype=bool))).tolist() == [0, 25, 50]


def test_cross_section_requires_100_names_and_warmup():
    b, _ = panel()
    m = market({k: b for k in range(100)})
    assert m.index.min() == 24 * H and m.loc[250 * H, "breadth"] == 1.0
    assert market({k: b for k in range(99)}).breadth.isna().all()


def test_match_constraints_and_no_outcome_filtering():
    b, m = panel(500)
    d = decisions(b, m)
    d["bucket"] = 0
    ix = np.arange(len(b))
    p = matches(d, np.array([250]), ix < 320, np.random.default_rng(4))
    i, j = p[0]
    assert i == 250 and j < 320 and abs(j - i) > 25 and j // 6 % 4 == i // 6 % 4
    assert d.base.iloc[j] and not d.short.iloc[j]
    picks = sample(b, d, 200 * H, 400 * H, np.random.default_rng(4)).assign(
        source="archive", symbol="TEST"
    )
    assert picks.control.tolist() == [False, True]
    assert len(required(picks)) == 2
    empty = sample(b, d, 300 * H, 400 * H, np.random.default_rng(4))
    assert empty.empty


def test_right_censored_alert_stays_visible_without_invented_outcome():
    b, m = panel(260)
    d = decisions(b, m)
    x = sample(b, d, 200 * H, 330 * H, np.random.default_rng(1)).assign(
        source="quote", symbol="TEST"
    )
    assert len(x) == 1 and not x.complete.any()
    assert x.target.isna().all() and required(x).empty
    assert x.pre_count.iloc[0] == 168
