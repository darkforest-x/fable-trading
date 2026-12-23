"""Eligibility and one-shot timing for the ranked 60-contract observation."""

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import m1d_rank_sighting as g


def test_sighting_configuration():
    cfg, cut = g.config()
    assert len(cfg["symbols"]) == 60
    assert g.f.ms(cfg["registered"]) < cut
    assert not cfg["production_eligible"]


def test_first_close_prefix_only():
    q = g.o.QUARTER
    bars = np.array(
        [
            [i * g.o.FIVE, 98, hi, 96, cl]
            for i, (hi, cl) in enumerate([(101, 100), (100, 99), (99, 97), (500, 407)])
        ]
    )
    book = {("S", "5m"): (bars, "native")}
    item = {
        "reason": None,
        "review": {"t": q, "symbol": "S"},
        "features": [0, 97, 0, 0, 0, 0, 0, 0, 100, 101],
        "passes": True,
    }
    assert g.labels(item, book, {"S": [20, "500"]}) == ["prior20", "held20"]
    assert 500 not in item["subbars"]
    assert g.labels(item, book, {"S": [21, "450"]}) == []
    bars[1, 4] = 100
    assert g.labels(item, book, {"S": [20, "500"]}) == ["prior20"]
    item["passes"] = False
    assert g.labels(item, book, {"S": [1, "900"]}) == []


def test_no_retry_or_backfill(tmp_path, monkeypatch):
    monkeypatch.setattr(g, "ROOT", tmp_path)
    monkeypatch.setattr(g, "config", lambda: ({}, 2))
    monkeypatch.setattr(g.f, "now", lambda: 2)
    with pytest.raises(ValueError):
        g.run()
    monkeypatch.setattr(g.f, "now", lambda: 1)
    (tmp_path / "started.json").write_text("{}")
    with pytest.raises(ValueError):
        g.run()
