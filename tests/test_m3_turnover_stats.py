"""Check rank selection, control denominators and within-hour weighting."""

import numpy as np
import pandas as pd
import pytest

from yoyo.research_workspace.m3_turnover_stats import (
    MEASURES,
    compare,
    interval,
    summary,
)


def test_top_and_hour_expectation():
    x = pd.DataFrame(
        {
            "decision_ms": [1] * 5 + [2] * 15,
            "week_ms": [0] * 5 + [1] * 15,
            "symbol": list(range(20)),
            "n": [5] * 5 + [15] * 15,
            "k": [1] * 5 + [2] * 15,
            "surge_rank": list(range(1, 6)) + list(range(1, 16)),
            "hit": [1] + [0] * 4 + [1, 1] + [0] * 13,
            "lead_hours": 1,
        }
    )
    x["surge"] = -x.surge_rank
    for k in MEASURES:
        if k not in x:
            x[k] = 0.0
        x["ctrl_" + k] = 0.0
    x.loc[0, "ctrl_hit"] = np.nan
    y = compare(x, "surge", MEASURES)
    assert y["hits"] == 3 and y["paired_n"] == 2 and y["recall"] == 1
    assert y["uniform"]["hit"] == pytest.approx((1 / 5 + 4 / 15) / 3)
    assert y["hour_perm_p"] < 0.02
    assert y["lift_ci95"][0] > 0
    assert summary(x, MEASURES)["paired_n"] == 19
    with pytest.raises(ValueError):
        compare(x.drop(index=10), "surge", MEASURES)


def test_single_week_has_no_cluster_interval():
    assert interval([0, 0], [1, 0], [1, 1]) is None
