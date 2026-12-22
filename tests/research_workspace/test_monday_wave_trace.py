import numpy as np
import pandas as pd

from yoyo.research_workspace.spike_goal import monday_wave_trace as wave


def _mock_market(monkeypatch, n=100, anchor_through=None):
    ts = np.arange(n, dtype=np.int64) * 300_000
    frame = pd.DataFrame(
        {
            "ts": ts,
            "open": np.full(n, 100.0),
            "high": np.full(n, 100.1),
            "low": np.full(n, 100.1),
            "close": np.full(n, 100.1),
        }
    )
    monkeypatch.setattr(wave.events, "hourly", lambda _: pd.DataFrame({"ts": [0]}))
    monkeypatch.setattr(wave.events, "mondays", lambda _: [(0, 0, 100.0, 200.0)])

    def anchors(times, intervals):
        lows = np.full(n, 100.0)
        if anchor_through is not None:
            lows[anchor_through + 1 :] = np.nan
        highs = np.full(n, 200.0)
        ready = np.zeros(n)
        return np.vstack([lows, highs, ready])

    monkeypatch.setattr(wave.events, "anchors", anchors)
    monkeypatch.setattr(
        wave.events,
        "features",
        lambda data, hour: (np.ones(n, dtype=int), np.ones(n), np.zeros(n)),
    )
    monkeypatch.setattr(wave.events, "pivots", lambda values, side: np.full(n, np.nan))
    return frame


def test_deeper_replacements_and_reclaims_are_indexed_at_observable_closes(monkeypatch):
    frame = _mock_market(monkeypatch)
    for i, low in ((20, 99.8), (21, 99.7), (22, 99.6)):
        frame.loc[i, ["high", "low", "close"]] = [100.2, low, 100.0 if i < 22 else 100.1]
    frame.loc[23, "close"] = 101.6

    result = wave.trace(frame)

    assert result[wave.COLUMNS].shape == (1, len(wave.COLUMNS))
    row = result.iloc[0]
    assert row.side == 1
    assert row.first_sweep_i == 20
    assert row.sweep_i == 22
    assert row.replacements == [21, 22]
    assert row.reclaim_i == 22
    assert row.later_reclaim_i == 23
    assert row.confirm_i == 23
    assert row.level == 100.0
    assert row.msb == 101.5
    assert np.isclose(row.stop, 99.4)


def test_expired_pending_restarts_and_confirmation_can_cross_anchor_expiry(monkeypatch):
    frame = _mock_market(monkeypatch, anchor_through=45)
    frame.loc[20, ["high", "low", "close"]] = [100.2, 99.8, 100.0]
    frame.loc[45, ["high", "low", "close"]] = [100.2, 99.7, 100.0]
    frame.loc[46, "close"] = 101.6

    result = wave.trace(frame)

    assert len(result) == 1
    row = result.iloc[0]
    assert row.first_sweep_i == 45
    assert row.sweep_i == 45
    assert row.replacements == []
    assert row.reclaim_i == 46
    assert row.later_reclaim_i == 46
    assert row.confirm_i == 46
