from types import SimpleNamespace

from yoyo.research_workspace.spike_goal.precision import native_prices, summarize


def test_micro_price_veto_and_unchanged_volume():
    t = 120
    bar = dict(t=60000*t, o=.00000462,h=.00000492,l=.00000454,c=.00000484,rv=.892736104)
    feed = SimpleNamespace(series=([],[bar],[]))
    old = dict(hours=[[t, .000005, .000005, .000005, .000005, .892736]],
               swings={"high":[.000006],"low":[]},volume=[1.234,.893,1.651])
    raw = native_prices(old,feed,lambda data,side: [(1,.00000576,2)] if side>0 else [])
    assert raw["hours"][0][4] == bar["c"]
    assert (bar["c"]/.0000045-1)*100 < 8 < (old["hours"][0][4]/.0000045-1)*100
    assert raw["volume"] == old["volume"] and raw["hours"][0][-1] == old["hours"][0][-1]
    assert raw["swings"]["high"] == [.00000576] and old["swings"]["high"] == [.000006]


def test_reason_change_is_not_an_admission():
    s = summarize([dict(veto=[True,False],clock_ok=True,old=dict(skip="extended"),new=dict(skip="volume"))])
    assert s["changed_reason"] == 1 and s["changed_plan"] == 0
