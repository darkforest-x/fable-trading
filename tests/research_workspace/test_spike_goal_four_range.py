"""Guard the distinction between M1 admissions and extension outcomes."""
from yoyo.research_workspace.spike_goal import four_range as m


def test_only_flagged_m1c_is_an_extension_but_all_m1_variants_are_kept():
    rows = [dict(model="M1-"+s,event=s,swept=True,levels=[]) for s in "ABCD"]
    rows += [dict(model="M1-C",event="other",swept=False,levels=[]),
             dict(model="M4-A",event="late",swept=True,levels=[])]
    assert m.tag(rows+[dict(model="M1-C",swept=True,event="no_plan")])=={"C"}
    assert [t["event"] for t in m.kept(rows)]==list("ABCD")+["other"]
