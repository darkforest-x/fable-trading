import pytest

from yoyo.research_workspace.spike_goal import chart_mac_half as m


def test_desktop_routing_applies_only_to_structure_chart():
    text = m.source()
    assert text.count("m15Candles: q")==1
    assert "evalPeriod: .m30, m15Candles: q" in text
    assert "candles: bars, ranges: ranges, m15Candles: []" in text
    assert "candles: bars, ranges: Array(ranges.suffix(1)), m15Candles: []" in text
    assert "history_checks" in text and "history_diffs" in text


def test_independent_v3_parity_and_history_count():
    row = dict(arm="V3")
    a = dict(week="w",period="p",half_sha="x",decisions=1,evaluated=3,rows=[row])
    b = dict(a,history_checks=2,history_diffs=0,rows=[row,dict(arm="V4.2")])
    assert m.compare([a,a],[b,b])==dict(checks=2,differences=0)
    with pytest.raises(AssertionError):
        m.compare([a],[dict(b,rows=[])])


def test_equal_signal_key_with_a_different_stop_is_a_changed_order():
    from yoyo.research_workspace.spike_goal import chart_mac_half_capital as cap
    t = dict(event="V4.2/a",model="M1-A",draw=0,price=2,stop=1,targets=[3,4],
             time=10,end_i=12,symbol="ETH",side=1)
    a = dict(tickets=[t],accounts={"V3":{}},reused=[])
    b = dict(a,tickets=[dict(t,stop=1.1)])
    assert cap.compare(a,b)["V4.2"]["modified"]==["V4.2/a"]
    with pytest.raises(AssertionError):
        cap.compare(a,a)


def test_score_is_current_for_controls_and_ambiguous_paths_without_changing_prior():
    from yoyo.research_workspace.spike_goal import chart_mac_half_capital as cap
    t = dict(event="V4.2/a",model="M1-C",score=75,draw=0,stop=1)
    old = dict(tickets=[t,dict(t,draw=1)],alternative=[t])
    fresh = [dict(t,score=85,arm="V4.2",stop=2)]
    new,changed = cap.priority_view(old,fresh)
    assert changed=={"V4.2/a":[75,85]}
    assert all(v["score"]==85 and v["stop"]==1 for v in new["tickets"]+new["alternative"])
    assert old["tickets"][0]["score"]==75
    with pytest.raises(AssertionError):
        cap.priority_view(old,[dict(t,score=85,arm="V3")])
