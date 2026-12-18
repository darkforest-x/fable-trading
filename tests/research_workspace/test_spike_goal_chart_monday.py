import pytest

from yoyo.research_workspace.spike_goal import chart_monday as m


def test_only_structure_charts_receive_extra_clocks():
    body = m.source()
    assert "V19WeekRange" not in body and "let wk" not in body and "PlaybookModelV3Engine" not in body
    assert "PlaybookModelV4Engine.compute(" in body and "2*decisions" in body
    assert "a.high" not in body and "a.low" not in body
    assert "stride(from: msg.start + 900" in body


def test_earlier_review_can_cancel_or_replace_a_later_plan_without_double_counting():
    early = dict(t=2,arm="V4.2")
    same = dict(t=3,arm="V3",levels=[1.,2.,3.])
    late = dict(same,arm="V4.2")
    old = dict(kept=same,replaced=late,cancelled=late)
    after = dict(kept=same,replaced=dict(late,t=2),cancelled=early,extra=dict(late,t=2))
    assert m.changes(old,after) == dict(add=["extra","replaced"],remove=["cancelled","replaced"],
                                       earlier=["cancelled","replaced"],newly_seen=["extra"],retained=1)
    for bad in (dict(kept=dict(same,t=2)),dict(cancelled=dict(early,t=3)),dict(extra=same)):
        with pytest.raises(AssertionError):
            m.changes(old,{**after,**bad})


def test_calendar_cutoff_allows_only_the_last_monday_expiry_to_move():
    t = dict(t=m.x.u.SPLIT-m.o.QUARTER,expires=m.x.u.SPLIT,week="2026-11-30",entry=21.)
    later = dict(t,expires=t["expires"]+m.p.DAY)
    assert m.overlap({"a":t},{"a":later}) == ["a"]
    for bad in (dict(later,entry=20.),dict(later,expires=m.x.u.SPLIT-1)):
        with pytest.raises(AssertionError):
            m.overlap({"a":t},{"a":bad})
