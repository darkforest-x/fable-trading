import pytest

from yoyo.research_workspace.spike_goal import leader_close as m


def test_only_exact_simultaneous_closes_without_changing_the_cutoff():
    guard = "c.time + 3600.0 > cut + 1.0"
    marker = "let btcIdx = btcIdxMap[nowTime]"
    result = m.align(marker+"\n"+guard)
    assert "nowCloseTime - 3600" in result and "useOriginalOpen ? nowTime" in result and guard in result
    for text in (marker,marker+marker+guard,guard):
        with pytest.raises(AssertionError):
            m.align(text)
    for close in [900,1800,2700,3600]:
        complete = [t for t in (-3600,0) if t+3600<=close]
        assert close-900 not in complete
        assert (close-3600 in complete) == (close==3600)


def test_weekly_prices_are_unavailable_in_the_monday_branch():
    code = m.bridge()
    assert code.index("if !isMonday")<code.index("let wk =")<code.index('collect("V3"')
    assert "let low, high: Double?" in code and "wk.readyTime" not in code


def test_existing_plan_cannot_be_advanced_or_repriced():
    old = dict(event="a",model="M1-A",t=2,close=5.)
    b = dict(rows=[old])
    m.verify(b,dict(rows=[dict(old,t=3),dict(event="b",model="M4-B")]))
    for new in (dict(old,t=1),dict(old,close=6.)):
        with pytest.raises(AssertionError):
            m.verify(b,dict(rows=[new]))


def test_executable_parent_cannot_skip_leadership_volume_or_clock_conditions():
    from yoyo.research_workspace.spike_goal import leader_close_capital as l
    parent = dict(model="M4-B",event="k",visible=3600000,follow=True,t=5400000,
                  entry_time=5700000,levels=[2.,4.,4.],symbol="X-USDT-SWAP",
                  leaders=["A","X"],volume=dict(impulse=2.,retest=.6))
    old = dict(engine=dict(inputs=[m.cm.FEED]),periods={})
    def verify(t):
        batch = dict(watches=[dict(event="k",t=t["visible"],target=4.)],rows=[t])
        l.verify(dict(inputs=[m.cm.FEED],batches=[batch]),old)
    verify(parent)
    for bad in (dict(visible=4500000),dict(entry_time=5400000),dict(leaders=["A","B"]),
                dict(volume=dict(impulse=2.,retest=1.))):
        with pytest.raises(AssertionError):
            verify(dict(parent,**bad))
