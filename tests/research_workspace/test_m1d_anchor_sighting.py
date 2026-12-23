import pytest

from yoyo.research_workspace.spike_goal import m1d_anchor_sighting as s


def test_anchor_membership_and_no_replay(tmp_path, monkeypatch):
    cfg, cut = s.config()
    assert len(cfg["symbols"]) == 57 and len(cfg["missing"]) == 3
    assert not cfg["production_eligible"]
    monkeypatch.setattr(s, "config", lambda: (cfg, cut))
    monkeypatch.setattr(s, "ROOT", tmp_path)
    monkeypatch.setattr(s.parent.f, "now", lambda: cut)
    with pytest.raises(ValueError):
        s.run()
    monkeypatch.setattr(s.parent.f, "now", lambda: cut - 1)
    (tmp_path / "started.json").write_text("{}")
    with pytest.raises(ValueError):
        s.run()


def test_one_fresh_close_before_next_quote():
    import json

    cfg, cut = s.config()
    before, seen, result = [
        json.loads((s.ROOT / f).read_text())
        for f in ("before.json", "first-seen.json", "summary.json")
    ]
    assert result["status"] == "observed"
    assert (
        seen["started"]
        < before["prepared"]
        < cut
        < seen["observed"]
        <= result["committed"]
        < cut + s.a.o.FIVE
    )
    assert result["orders"] == result["forward_adjudications"] == 0
    assert result["eligible"] == result["new"] == 0 and result["quotes"] == []
    assert set(seen["reads"]) == set(before["daily"]) == set(cfg["symbols"])
    for t0, t1 in seen["reads"].values():
        assert cut <= t0 <= t1 <= seen["observed"]
    panel = seen["panels"]["anchor"]
    assert before["prefix"]["anchor"] == panel["truncated"]
    assert panel["decisions"] == 57 * 211
    end = s.a.o.millis(before["week"])
    raw = {k: {int(t): v for t, v in vs.items()} for k, vs in before["daily"].items()}
    assert all(
        sorted(days) == list(range(end - 7 * s.a.w.DAY, end, s.a.w.DAY))
        for days in raw.values()
    )
    assert s.a.w.ranked(raw, before["week"]) == before["rank"]
