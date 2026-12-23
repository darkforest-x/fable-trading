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


def test_recorded_cut_has_a_prior_prefix_and_no_simulated_orders():
    import json

    cfg, cut = f.config()
    doc = json.loads((f.ROOT / "receipt.json").read_text())
    obs = json.loads(f.SIGNAL.read_text())
    assert set(obs["reads"]) == set(cfg["symbols"])
    assert obs["prepared"] < cut <= obs["observed"] <= doc["recorded"] < cut + f.o.FIVE
    assert obs["prior_prefix"] == obs["truncated"]
    assert doc["orders"] == doc["forward_adjudications"] == 0
    assert doc["files"][f.SIGNAL.name] == f.o.sha(f.SIGNAL)
    assert doc["source"] == f.o.sha(
        f.ROOT.parents[2] / "yoyo/research_workspace/spike_goal/m1d_first_seen.py"
    )
    for started, received in obs["reads"].values():
        f.validate_clock(cut, started, received, obs["observed"], cut + f.o.FIVE)
    assert all(v["review"]["t"] == cut for v in obs["new"])
    assert (
        doc["qualified"]
        == len(doc["next_closed_quotes"])
        == sum(v["passes"] for v in obs["new"])
    )
    for quote in doc["next_closed_quotes"]:
        assert doc["recorded"] < cut + f.o.FIVE <= quote["started"] <= quote["received"]


def test_late_confirmation_retries_without_treating_empty_as_zero(monkeypatch):
    cut = 2 * f.o.FIVE
    bars = np.array([[cut - f.o.FIVE, 10, 11, 8, 9, 1]])
    replies = iter([np.asarray([]), bars])
    monkeypatch.setattr(f.h.data, "api", lambda *args: (next(replies), "OKX"))
    monkeypatch.setattr(f, "now", lambda: cut + 1)
    monkeypatch.setattr(f.time, "sleep", lambda t: None)
    assert f.closed_update(None, "S", cut - f.o.FIVE, cut)[1] is bars
    monkeypatch.setattr(f, "now", lambda: cut + f.o.FIVE)
    with pytest.raises(ValueError, match="not confirmed"):
        f.closed_update(None, "S", cut - f.o.FIVE, cut)
