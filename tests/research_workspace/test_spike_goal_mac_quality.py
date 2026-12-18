import pytest

from yoyo.research_workspace.spike_goal import mac_quality as q


def test_native_boundaries_are_the_existing_swift_categories():
    text = q.SWIFT.read_text()
    for level,grade in [(85,"S"),(70,"A"),(55,"B")]:
        assert f'if clamped >= {level} {{ return "{grade}" }}' in text
    assert "".join(q.grade(v) for v in (0,54,55,69,70,84,85,100))=="CCBBAASS"


def test_controls_follow_source_grade_and_never_select_on_their_own_outcomes():
    rows = [dict(event="e",score=78,draw=j,net_r=j-1) for j in range(3)]
    assert q.labels(dict(tickets=rows))=={"e":"A"}
    with pytest.raises(AssertionError):
        q.labels(dict(tickets=[rows[0],dict(rows[1],score=55)]))
