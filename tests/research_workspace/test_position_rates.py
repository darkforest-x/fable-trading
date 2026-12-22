"""Funding boundaries are separate from price signals and execution fees."""
import numpy as np
import pandas as pd
from yoyo.research_workspace.spike_goal.position_rates import fee_estimate


def test_funding_requires_observed_brackets_and_excludes_open():
    frame = pd.DataFrame({'close': [100., 120., 125.]},
                         index=pd.date_range('2026-07-04 00:00', periods=3, freq='5min', tz='UTC'))
    t = frame.index[0].value//1000000
    h = 3600000
    jobs = pd.DataFrame({'side': [-1, 1], 'entry_i': [0, 1], 'exit_i': [0, 2], 'entry': [100, 100]})
    ticks = [[t-8*h, .003], [t, .001], [t+8*h, .002]]
    np.testing.assert_allclose(fee_estimate(ticks, frame, jobs), [-.001, 0])
    assert np.isnan(fee_estimate(ticks[:2], frame, jobs)[1])
    assert np.isnan(fee_estimate(ticks[::2], frame, jobs)).all()


def test_off_grid_print_is_preserved_and_same_exit_bar_is_unresolved():
    frame = pd.DataFrame({'close': [100.,120.,130.]},
                         index=pd.date_range('2026-07-04 00:00', periods=3, freq='5min', tz='UTC'))
    t = frame.index[0].value//1000000
    jobs = pd.DataFrame({'side':[1,1,1], 'entry_i':[1,1,2], 'exit_i':[1,2,2], 'entry':[100]*3})
    ticks = [[t-3600000, .003], [t+1000, .001], [t+3600000, .002]]
    np.testing.assert_allclose(fee_estimate(ticks,frame,jobs),[np.nan,.001,0],equal_nan=True)
