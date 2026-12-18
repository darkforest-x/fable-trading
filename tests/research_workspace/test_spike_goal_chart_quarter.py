import pytest

from yoyo.research_workspace.spike_goal import chart_quarter as x


def test_only_closed_decisions_can_enter_the_preset():
    tick = x.o.QUARTER
    t = dict(t=5*tick,origin=tick,arm="V3",model="M1-A",msb=3*tick,plan_time=4*tick,
             close=20.,reference=20.)
    x.check(t)
    for mutation in (dict(t=5*tick-1),dict(msb=6*tick),dict(plan_time=5*tick),dict(reference=20.01)):
        with pytest.raises(AssertionError):
            x.check(dict(t,**mutation))


def test_identity_ignores_the_probe_namespace_but_keeps_price_and_clock():
    t = dict(t=100,symbol="XYZ",close=10.,entry=11.,event="V4.2/xyz",arm="V4.2")
    alias = dict(t,arm="reclaim",event="reclaim/xyz",line=8)
    assert x.comparable(t) == x.comparable(alias)
    for change in (dict(t=110),dict(close=11.),dict(entry=9.)):
        assert x.comparable(t) != x.comparable(dict(alias,**change))


def test_exact_quote_reuses_the_correct_control_group():
    from yoyo.research_workspace.spike_goal import chart_quarter_capital as c
    quote = dict(symbol="A",price=100.,targets=[105.,111.],stop=95.,time=5,side=1,
                 end_i=10,score=70,matches=1,model="M1-C")
    def history(prefix):
        return dict(instruments={"A":dict(ohlc_sha256="sha",start=2)},alternative=[],
                    tickets=[dict(quote,draw=k,event=prefix,legs=[dict(key=prefix+f"/{k}/0")]) for k in (0,1)])
    lookup = c.reuse(c.assemble([history("first"),history("last")]))
    parents = {"test/"+str(k):dict(quote,draw=k,score=80,event="test") for k in (0,1)}
    copied,alt = lookup("A","sha",parents,0)
    assert [t["reused_from"] for t in copied] == ["last","last"] and not alt
    assert copied[1]["legs"][0]["key"] == "test/1/0"
    assert copied[0]["score"] == 80
    with pytest.raises(AssertionError):
        lookup("A","different",parents,0)
    parents["test/0"]["stop"] = 96.
    assert lookup("A","sha",parents,0) == ([],[])
