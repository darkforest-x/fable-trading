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


def test_observed_cut_has_full_universe_and_prior_prefix():
    import json

    cfg, cut = g.config()
    before, seen, result = [
        json.loads((g.ROOT / f).read_text())
        for f in ("before.json", "first-seen.json", "summary.json")
    ]
    assert result["status"] == "observed"
    assert (
        seen["started"]
        < before["prepared"]
        < cut
        < seen["observed"]
        <= result["committed"]
        < cut + g.o.FIVE
    )
    assert result["orders"] == result["forward_adjudications"] == 0
    assert result["eligible"] == 0 and result["new"] == 0 and result["quotes"] == []
    assert set(seen["reads"]) == set(before["daily"]) == set(cfg["symbols"])
    for t0, t1 in seen["reads"].values():
        assert cut <= t0 <= t1 <= seen["observed"]
    for name in ("old", "other"):
        assert before["prefix"][name] == seen["panels"][name]["truncated"]
    assert (
        26 * seen["panels"]["other"]["decisions"]
        == 35 * seen["panels"]["old"]["decisions"]
    )
    end = g.o.millis(before["week"])
    raw = {
        s: {int(k): v for k, v in rows.items()} for s, rows in before["daily"].items()
    }
    assert all(
        sorted(x) == list(range(end - 7 * g.w.DAY, end, g.w.DAY)) for x in raw.values()
    )
    assert g.w.ranked(raw, before["week"]) == before["rank"]
