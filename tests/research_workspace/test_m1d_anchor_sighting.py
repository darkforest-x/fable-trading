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
