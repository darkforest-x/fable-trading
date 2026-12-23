"""Check closed-month visibility, matched clocks and event weighting."""

import numpy as np
import pandas as pd
import pytest

from yoyo.research_workspace.spike_goal import m1d_regime as r


def test_prior_close_only():
    instant = r.o.millis("2025-03-01")
    rows = [
        [str(instant + i * r.DAY), 0, 0, 0, 300 + i, 0, 0, 0, "1"]
        for i in range(-220, 31)
    ]
    a = r.months(rows)["2025-03"]
    assert a["trend"] == a["realized"] == "up"
    rows[-1][4] = 1
    other = r.months(rows)["2025-03"]
    assert other["trend"] == "up" and other["realized"] == "down"
    assert r.months(rows[:-1])["2025-03"]["change"] is None
    assert r.months(rows[1:])["2025-03"]["trend"] == "unknown"
    with pytest.raises(AssertionError):
        r.months(rows[:60] + rows[61:])
    rows[0][-1] = "0"
    with pytest.raises(AssertionError):
        r.months(rows)


def test_trend_and_controls():
    assert r.classify(np.arange(220)[::-1]) == "down"
    assert r.classify(np.ones(220)) == "transition"
    assert r.classify(np.r_[np.arange(219), 1]) == "transition"
    assert r.same_month("2026-01", [("2025-01", 1), ("2026-02", -2)]) == (0, None)
    assert r.same_month("2026-01", [("2025-12", 3), ("2026-01", -1)]) == (1, -1)
    assert r.same_month("2026-01", [("2026-01", 3), ("2026-01", -1)]) == (2, 1)
    assert r.utc_month(r.o.millis("2026-01-01") - 1) == "2025-12"


def test_event_weighting_and_unmatched():
    df = pd.DataFrame(
        {
            "week": ["a", "a", "b", "c"],
            "net_r": [1, 1, 4, -10],
            "random_r": [0, 0, 3, None],
            "net_u": [1, 1, 4, -10],
            "gross_u": [1, 1, 4, -10],
        }
    )
    result = r.describe(df, {"seed": 123, "bootstrap_draws": 100})
    assert result["n"] == 4 and result["matched"] == 3 and result["matched_weeks"] == 2
    assert result["net_u"] == -4 and result["win_rate"] == 0.75
    assert result["paired_actual_r"] == 2 and result["paired_random_r"] == 1
    assert result["low"] == result["high"] == 1
