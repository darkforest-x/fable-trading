"""M1-D screening boundaries, signed geometry and fixed confirmation clock."""
import numpy as np
import pandas as pd
import pytest

from yoyo.research_workspace import m1d_shape as study


def test_independent_features_and_inclusive_boundaries():
    # Row 1 passes only the body cut. Row 2 passes only the clearance cut.
    args = ([100, 100], [100, 105], [90, 85], [93, 90], [101, 105], [7, 10])
    ratio, depth = study.geometry(*map(np.array, args))
    np.testing.assert_allclose(ratio, [.7, .5])
    np.testing.assert_allclose(depth, [8/7, 1.5])
    assert (depth > 1).all()
    features = pd.DataFrame({"v0.8": ratio, "v0.9": depth})
    masks = study.screens(features, lambda s, cuts: pd.concat([s >= k for k in cuts], axis=1))
    assert masks["v0.4"].all()
    assert masks["v0.8_ge_0.70"].tolist() == [True, False]
    assert masks["v0.9_ge_1.50"].tolist() == [False, True]
    assert len(masks.columns) == 11


@pytest.mark.parametrize("idx,value", [(1, 99), (2, 91), (3, 91), (4, 100), (5, np.nan), (5, 0)])
def test_fail_closed_on_invalid_or_out_of_baseline(idx, value):
    vals = [100, 105, 89, 90, 102, 10]
    vals[idx] = value
    with pytest.raises(ValueError):
        study.geometry(*(np.array([x]) for x in vals))


def test_hour_lookup_ignores_next_bar_and_rejects_gaps(monkeypatch, tmp_path):
    monkeypatch.setattr(study, "SHARED", tmp_path)
    subdir = tmp_path / "data_1h"
    subdir.mkdir()
    meta = pd.Series({"tick": 1., "dec": 0}, name="X")
    g = pd.DataFrame([dict(confirm_close_ms=2*study.H, tick=1., confirm_open=100, confirm_high=102,
                           confirm_close=90, atr_prev_ticks=10., msb_price=105, body_ticks=10, score=1.)],
                     index=[42])
    for future_low in (1, 80):
        np.savez(subdir / "X.npz", ts=[study.H, 2*study.H], open=[100, 90], high=[102, 120],
                 low=[87, future_low], close=[90, 85])
        # Stub only the tick adapter, so the unit test does not require the market archive.
        class Grid:
            @staticmethod
            def snap_ohlc_to_tick(*values):
                return values[:4]
        monkeypatch.setattr(study, "library", Grid)
        observed = study.measure(g, meta)
        assert observed.index.tolist() == [42]
        np.testing.assert_allclose(observed.iloc[0], [87, 10/15, 1.5, .5])
    with pytest.raises(ValueError, match="Missing confirmation"):
        study.measure(g.assign(confirm_close_ms=2*study.H+1), meta)


def test_crowding_tie_breaks_by_clock_not_pnl():
    g = pd.DataFrame({"confirm_close_ms": [50, 50, 20, 20], "net_r": [99, 0, -10, 1]})
    assert study.crowded_hour(g) == study.crowded_hour(g.iloc[::-1]) == 20
