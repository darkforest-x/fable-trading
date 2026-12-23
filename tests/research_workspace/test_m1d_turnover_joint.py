from yoyo.research_workspace.spike_goal import m1d_turnover_joint as t


def test_appending_signs_keeps_calendar_family_and_draws():
    cfg = t.config()
    assert len(t.common.calendar(cfg)) == 236
    assert len(set(cfg["arms"])) == 18
    assert cfg["arms"][-2:] == ["rising", "falling"]
    assert cfg["blocks"] == [4, 1] and cfg["draws"] == 10000
    assert cfg["level"] == 0.95
