from yoyo.research_workspace.spike_goal import mac_break_plans as study


def test_select_model_without_prior_outcome_or_controls():
    rows = [dict(model=model,draw=0,event=model) for model in ("M1-C","M2-A","M3-A","M4-A","M2-D")]
    rows.append(dict(draw=1,event="other",model="M4-A"))
    assert study.select(rows)=={"M2-A","M4-A"}


def test_only_actual_admissions_consume_capital_and_time():
    items = [dict(event="a",model="M4-A",net_r=-1.1,i=0,last=12),
             dict(event="b",model="M2-A",net_r=9,i=2,last=100)]
    cash = dict(accepted=[dict(event="a",net=-11,risk=10)],skips=[["b","capacity"]])
    info = study.split(items,cash)
    assert info["M2-A"]==dict(n=1,funded=0,net=0,hours=0,skipped={"capacity":1})
    assert info["M4-A"]==dict(n=1,funded=1,net=-11,hours=1,skipped={})
