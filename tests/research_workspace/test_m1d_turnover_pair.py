import pytest

from yoyo.research_workspace.spike_goal import m1d_turnover_pair as m


@pytest.mark.parametrize(
    "left,right,labels",
    [
        (True, True, ["either", "both"]),
        (True, False, ["either", "only_rank"]),
        (False, True, ["either", "only_rising"]),
        (False, False, []),
    ],
)
def test_original_ticket_enters_union_once(left, right, labels):
    assert m.labels(left, right) == labels
    assert m.combine(left, right, True) == ("both" in labels)
    assert m.combine(left, right, False) == ("either" in labels)


def test_exclusive_groups_cannot_win_selection():
    cfg = m.config()
    assert cfg["paths"] == ["either", "both"]
    window = {k: {"pass": k not in cfg["paths"]} for k in m.LABELS}
    choose = m.r.scoped(m.rv.v.choose, CANDIDATES=m.CANDIDATES)
    assert choose([window] * 2, [window] * 4) is None
