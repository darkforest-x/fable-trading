from yoyo.research_workspace.spike_goal import demand_ablation as d


def test_only_m4a_removed_relative_to_warning_only():
    rows = [dict(model=model,draw=draw) for model in ("M1-C","M2-D","M2-A","M4-A","M4-B") for draw in range(3)]
    kept = d.omit(rows)
    assert kept==[r for r in rows if r["model"] in ("M1-C","M2-A","M4-B")]
    assert len(kept)==9
