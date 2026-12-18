"""Check that warning treatment is independent of downstream outcomes."""
from yoyo.research_workspace.spike_goal import chart_warning as x


def test_all_and_only_the_trap_and_its_controls_are_removed():
    rows = [dict(model=m,draw=i,event=m,matches=2) for m in ("M1-C","M2-D","M2-A","M4-A") for i in range(3)]
    for _,group in x.cc.groups(rows):
        assert [t["model"] for t in x.eligible(group)]==["M1-C","M2-A","M4-A"]
        enriched = [dict(t,net_r=100 if t["model"]=="M2-D" else -1) for t in group]
        assert [t["model"] for t in x.eligible(enriched)]==["M1-C","M2-A","M4-A"]
