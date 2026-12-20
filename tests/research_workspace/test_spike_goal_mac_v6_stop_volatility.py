import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_stop_volatility as study


def test_only_log_changes_through_the_quote_and_scale_free_stop():
    t = np.arange(289)*study.m.o.FIVE
    p = np.ones(289)*100.
    p[-2] = 101.
    buy = study.feature(t, p, int(t[-1]), 1, 100., 99.)
    sell = study.feature(t, p*2, int(t[-1]), -1, 200., 202.)
    assert buy["ratio"] == pytest.approx(np.sqrt(2)*np.log(1.01)/.01)
    assert sell["ratio"] == buy["ratio"]
    with pytest.raises(ValueError):
        study.feature(t, p, int(t[-2]), 1, 100., 99.)
    with pytest.raises(ValueError):
        study.feature(t[1:], p[1:], int(t[-1]), 1, 100., 99.)
    with pytest.raises(ValueError):
        study.feature(t, p, int(t[-1]), 1, 100., 101.)
    p[5] = np.nan
    with pytest.raises(ValueError):
        study.feature(t, p, int(t[-1]), 1, 100., 99.)


def test_tied_drawdown_zeros_keep_average_ranks():
    assert study.ranks([0, -1, 0, 2, 0]).tolist() == [3, 1, 3, 5, 3]
    rows = [dict(ratio=float(i), points=-i) for i in (1, 2, 2, 3)]
    assert study.association(rows, "points") == pytest.approx(-1.)
    assert study.association([dict(r, points=0) for r in rows], "points") is None
    assert study.association([], "points") is None
    with pytest.raises(ValueError):
        study.ranks([1, np.nan])
