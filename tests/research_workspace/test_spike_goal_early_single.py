import pytest

from yoyo.research_workspace.spike_goal import early_single as e


def test_compare_only_strips_quote_fields_and_ignores_future():
    a = dict(event="a",t=5,score=6)
    b = dict(event="b",t=10,score=4)
    assert e.compare([a],[dict(a,entry_time=8,entry=1,week="w"),b],5)==1
    with pytest.raises(AssertionError):
        e.compare([a],[dict(a,score=7)],5)
    with pytest.raises(AssertionError):
        e.compare([a],[a,b],10)


def test_native_chart_observes_btc_and_never_builds_an_unfinished_week():
    source = e.chart.source()
    assert "for sym in msg.book.keys.sorted() {" in source
    assert source.index("if !isMonday {")<source.index("let wk = ")
    assert "let interval = 900.0" in source and "rangePeriod: .h1" in source
