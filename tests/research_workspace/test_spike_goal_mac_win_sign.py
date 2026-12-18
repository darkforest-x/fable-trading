from yoyo.research_workspace.spike_goal import mac_win_sign as study


def test_hindsight_is_strictly_positive_per_clock_without_reranking():
    rows = [dict(event="a",net_r=0.1),dict(event="b",net_r=0),dict(event="c",net_r=7)]
    controls = [dict(event="a",net_r=-1),dict(event="b",net_r=3)]
    assert study.positive(rows)==[rows[0],rows[2]]
    assert study.positive(controls)==[controls[1]]


def test_summarize_blocked_winners_without_releasing_labels():
    rows = [dict(event="a",net_r=0.1,i=5,last=29),dict(event="b",net_r=3,i=6,last=12)]
    out = study.utilization(rows,[dict(event="a")],[["b","capacity"]])
    assert out["funded"]==dict(n=1,mean_hours=2.,mean_net_r=.1)
    assert out["capacity"]==dict(n=1,mean_hours=.5,mean_net_r=3.)
