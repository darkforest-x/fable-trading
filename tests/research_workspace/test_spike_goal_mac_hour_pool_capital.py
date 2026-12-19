import pytest

from yoyo.research_workspace.spike_goal import mac_hour_pool_capital as h


def source(tag):
    group = [dict(event=tag+"/"+m,model=m,draw=d) for m in ("M1-A","M2-D","M4-A") for d in (0,1,2)]
    return dict(tickets=group,alternative=group[::3])


def test_merge_disjoint_partitions_keeps_controls_and_both_m4_paths():
    merged = h.joined(source("V3"),source("V4.2"))
    assert len(merged["tickets"])==12 and len(merged["alternative"])==4
    assert all(t["model"]!="M2-D" for t in merged["tickets"])
    assert {t["event"] for t in merged["alternative"]}=={t["event"] for t in merged["tickets"]}


def test_overlap_or_orphan_control_fails_closed():
    with pytest.raises(AssertionError):
        h.joined(source("V3"),source("V3"))
    with pytest.raises(AssertionError):
        h.joined(dict(tickets=[],alternative=source("V4.2")["tickets"]))
