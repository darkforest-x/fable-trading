from yoyo.research_workspace.spike_goal import m1d_turnover_removal as study


def test_two_frozen_arms_do_not_change_the_earlier_protocol():
    cfg = study.config()
    assert cfg["arms"] == ["rising", "either"]
    assert list(study.e.q.ARMS) == ["prior20", "held20"]
    assert study.removal.roster(cfg) == study.removal.roster(study.removal.config())
