"""Only pre-fill geometry groups archived returns. Controls stay paired by signal."""
import pytest
from yoyo.research_workspace.spike_goal import m1b_room as study


def test_price_before_fill_and_equality():
    s = dict(side=-1, close=1.1, mid=1.0, stop=1.2, entry=1.02, net=-1)
    assert study.room(s) == (1, True)
    assert study.room(dict(s, entry=1.19, net=1)) == (1, True)
    assert study.room(dict(s, close=1.05))[1] is False
    with pytest.raises(ValueError):
        study.room(dict(s, close=1.2))


def sample(i, covers, net, control):
    return dict(symbol=str(i), event=str(i), ratio=2 if covers else .5, covers=covers,
                net=net, gross=net+.001, control=control, edge=net-control,
                controls=[control-.01, control+.01], week=i//2)


def test_whole_weeks_and_control_differencing():
    rows = [sample(0, True, .02, .03), sample(1, False, .01, 0),
            sample(2, True, .04, .05), sample(3, False, .03, .02)]
    result = study.compare(rows)
    assert result["gaps"]["valid"] == study.DRAWS
    assert result["gaps"]["edge"]["ci95"] == pytest.approx([-.02, -.02])
    assert result["gaps"]["net"]["gap"] == pytest.approx(.01)
    assert result["covers"]["without_best"]["net"] == .02
    assert result["covers"]["control"]["n"] == 4
    assert result["concordance"]["net"] == .75
    assert result["concordance"]["edge"] == 0


def test_absent_group_cannot_be_a_zero_return():
    result = study.compare([sample(0, False, .01, .02)])
    assert result["covers"] is None
    assert result["gaps"]["net"]["ci95"] is None
    assert result["gaps"]["net"]["gap"] is None
