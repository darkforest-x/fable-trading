"""Rank conditioning, week clusters and full launch denominators."""

import pandas as pd
import pytest

from yoyo.research_workspace.independent_lead_stats import (
    H,
    ci,
    coverage,
    rank_null,
    week,
)


def test_week_and_cluster_resampling():
    ts = pd.Series(
        [
            pd.Timestamp(t).value // 1000000
            for t in ["2026-11-02T04:00:00Z", "2026-11-02T05:00:00Z"]
        ]
    )
    labels = week(ts)
    assert labels.nunique() == 2
    x = pd.DataFrame({"week": ["a", "a", "b"]})
    assert ci(x, [0, 0, 1], {"seed": 2, "replicates": 999}) == [0, 1]


def test_conditional_null_and_ties():
    x = pd.DataFrame(
        {
            "symbol": ["A", "A", "B", "B"],
            "bucket": [1, 1, 1, 2],
            "pre_count": [168, 150, 152, 151],
            "target": [1, 0, 1, 0],
        }
    )
    z = rank_null(x, "pre")
    assert z["expected_hits"] == 1.5 and z["expected_rate"] == 0.75 and z["auc"] == 1
    assert 0.46 < z["p_upper"] < 0.54


def test_census_coverage_includes_unwarned_and_excludes_boundary():
    l = pd.DataFrame(
        {
            "decision_ms": [30 * H, 55 * H, 90 * H],
            "symbol": ["A", "B", "C"],
            "common": [True, True, False],
        }
    )
    x = pd.DataFrame(
        {
            "decision_ms": [28 * H],
            "symbol": ["A"],
            "complete": [True],
            "target": [1],
            "lead": [2.0],
        }
    )
    for k in [
        "stage_ready",
        "stage_local",
        "stage_quiet",
        "stage_early",
        "prior_raw",
        "prior_setup",
    ]:
        l[k] = True
    for k in ["candidate", "pre", "pulse", "relative"]:
        l[k + "_lead"] = [2, 0, 0]
        l[k + "_usable"] = [True, False, False]
        x[k + "_count"] = 160
    r = coverage(l, x, 0, 100 * H)
    assert r["all_launches"] == 3 and r["common"] == 2 and r["pre"]["recall"] == 0.5
    l.loc[0, "pre_usable"] = False
    with pytest.raises(ValueError):
        coverage(l, x, 0, 100 * H)
