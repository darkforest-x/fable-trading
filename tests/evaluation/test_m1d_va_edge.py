"""Disjoint edges, one-week limitations and week-weighted attribution."""

import pandas as pd
import pytest

from yoyo.evaluation import m1d_va_edge as m


def sample():
    return pd.DataFrame(
        {
            "week": ["a", "a", "b", "b", "c", "d"],
            "category": ["VAH", "VAL", "VAH", "VAL", "VAH", "both"],
            "net_r": [1, 3, 0, 4, 2, 20],
            "excess": [1, 1, 0, 2, 2, 0],
        }
    )


def test_joint_contrasts_do_not_double_count_both():
    g = sample()
    r = m.contrast(g)
    assert r["net_r"]["VAL_minus_VAH"]["mean"] == pytest.approx(2.5)
    assert r["net_r"]["common_weeks"] == {"n": 2, "equal_week_gap": 3}
    assert r["excess"]["VAL_minus_VAH"]["mean"] == 0.5
    assert 0 < r["net_r"]["VAL_minus_VAH"]["valid_draws"] < m.CFG["draws"]


def test_singleton_cannot_create_a_precision_claim():
    g = sample().drop(index=3)
    result = m.contrast(g)["net_r"]
    assert result["VAL"]["ci"] is None
    assert result["VAL_minus_VAH"]["ci"] is None
    assert result["VAH"]["ci"] is not None


def test_missing_edge_has_no_denominator():
    out = m.contrast(sample().query("category=='VAH'"))["net_r"]
    assert out["VAL_minus_VAH"] == {"mean": None, "valid_draws": 0, "ci": None}
