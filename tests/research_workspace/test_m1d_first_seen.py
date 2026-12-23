"""Bound the one-shot recorder by the market clock, not later discoveries."""

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import m1d_first_seen as f


def test_no_backfill_even_when_old_event_is_republished_at_cut():
    old = {"event": "a", "t": 500}
    recent = {"event": "b", "t": 1000}
    later = {"event": "a", "t": 1000}
    assert f.first_only([{"rows": [old]}, {"rows": [later, recent]}], 1000) == (
        [recent],
        1,
        1,
    )
    with pytest.raises(AssertionError):
        f.first_only([{"rows": [recent]}], 500)


def test_no_credit_before_close_or_at_next_quote_or_after_deadline():
    f.validate_clock(100, 101, 105, 200, 300)
    for t0, t1, t2, deadline in [
        (0, 104, 200, 300),
        (110, 109, 200, 300),
        (110, 111, 300, 300),
        (110, 120, 100 + f.o.FIVE, 900000),
    ]:
        with pytest.raises(ValueError):
            f.validate_clock(100, t0, t1, t2, deadline)


def test_write_once_preserves_first_observation(tmp_path):
    filename = tmp_path / "event.json"
    f.write_once(filename, {"cut": 100})
    with pytest.raises(FileExistsError):
        f.write_once(filename, {"cut": 200})
    assert "100" in filename.read_text()


def test_future_move_does_not_rewrite_first_closed_features():
    t = 9 * f.m.rule.HOUR
    bars = np.tile([0, 10, 11, 8, 9.0, 1], (116, 1))
    bars[:, 0] = np.arange(len(bars)) * f.o.FIVE
    r = {
        "t": t,
        "close": 9.0,
        "high": 10.0,
        "extreme": 13.0,
        "line": 12.0,
        "low": 5.0,
        "stop": 13.1,
    }
    v = f.causal_features(r, bars)
    bars[bars[:, 0] >= t, 1:] = 3000
    assert f.causal_features(r, bars) == v
    assert f.causal_features(r, bars[:108]) == v
