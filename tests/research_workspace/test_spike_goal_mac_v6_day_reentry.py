import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_day_reentry as study


def sample():
    times = np.arange(291)*study.m.o.FIVE
    bars = np.tile([90., 110., 100.], (len(times), 1))
    bars[0] = [5., 500., 10.]
    bars[1, 0] = 88.
    bars[288, 1] = 112.
    return times, bars


@pytest.mark.parametrize("side,before,after,want", [
    (1, 87., 89., True), (1, 87., 88., False), (1, 88., 89., False), (1, 89., 90., False),
    (-1, 113., 111., True), (-1, 112., 111., False), (-1, 113., 112., False)])
def test_prior_day_extremes_exclude_current_day_and_old_midnight(side, before, after, want):
    times, bars = sample()
    bars[-2:] = [[85., 117., before], [86., 116., after]]
    out = study.signal(times, bars, int(times[-1]), side)
    assert (out["start"], out["end"], out["low"], out["high"]) == (0, study.DAY, 88., 112.)
    assert out["supplement"] is want


def test_midnight_uses_day_before_candle_open_and_never_pads():
    times, bars = sample()
    times += (288-2)*study.m.o.FIVE
    more = np.arange(577)*study.m.o.FIVE
    rows = np.tile([90., 110., 100.], (len(more), 1))
    rows[-2] = [88., 105., 89.]
    assert study.signal(more, rows, int(times[-1]), 1)["supplement"]
    assert study.signal(times, bars, int(times[-1]), 1)["reason"] == "incomplete"
    rows[287] = np.nan
    assert study.signal(more, rows, int(times[-1]), 1)["reason"] == "incomplete"
    with pytest.raises(ValueError):
        study.signal(times, bars, int(times[-2]), 1)


def test_one_bad_constituent_cannot_be_hidden_by_daily_extremes():
    times, bars = sample()
    bars[123, 1] = 96.
    with pytest.raises(ValueError):
        study.signal(times, bars, int(times[-1]), 1)
