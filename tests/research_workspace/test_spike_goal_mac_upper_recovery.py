from pathlib import Path

import pytest

from yoyo.research_workspace.spike_goal import mac_upper_recovery as x


def test_swift_delta_is_pinned_and_leaves_original_short_plan():
    folder = Path("yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Core")
    original = "".join((folder/(k+".swift")).read_text() for k in x.radar.ENGINES)
    mod = x.mirror(original)
    assert "bar.high > original.upper1618" in mod
    assert "bars[last - count].close > original.high, bars[last].close > original.high" in mod
    assert mod.count("bar.close > original.upper1618")==2
    assert "recovery ? range.high" in mod and "range.high, swpHi" in mod
    assert "if recovery && b.close <= range.mid" in mod
    for anchor in ("slPrice: swpHi * 1.0015","tpPrice: range.low","tpMidPrice: range.mid"):
        assert mod.count(anchor)==original.count(anchor)>0
    with pytest.raises(ValueError):
        x.mirror(mod)
    assert "a.isRecovery && a.kind == .m1d" in x.source()
    assert "let low, high: Double?" in x.source()
    assert "a.low" not in x.source() and "a.high" not in x.source()


def example():
    q = x.o.QUARTER
    return dict(ready=0,broken=8*q,origin=7*q,msb=9*q,plan_time=9*q,t=10*q,
                low=100,high=120,mid=110,line=120+.618*20,target=100,close=119,reference=119,
                extreme=134,stop=134*1.0015,recovery=True,model="M1-D",side=-1,swept=True)


def test_first_possible_signal_is_strictly_after_both_break_and_msb():
    r = example()
    x.check(r,0,r["t"])
    for k,v in (("broken",9*x.o.QUARTER),("msb",r["t"]),("origin",r["msb"]),("target",110),
                ("mid",115),("stop",134),("swept",False),("close",121),("side",1)):
        with pytest.raises(AssertionError):
            x.check(dict(r,**{k:v}),0,r["t"])


def test_orders_keep_freshness_delay_and_short_exit_prices():
    from yoyo.research_workspace.spike_goal import mac_upper_recovery_capital as book
    r = example()
    r.update(entry=118,score=65,entry_time=r["t"]+x.o.FIVE,expires=r["t"]+x.radar.HOUR,
             levels=[r["stop"],r["mid"],r["low"]])
    book.verify(r,0,r["expires"],0.)
    for k,v in (("entry_time",r["t"]),("levels",[r["stop"],109,100]),("entry",110)):
        with pytest.raises(AssertionError):
            book.verify(dict(r,**{k:v}),0,r["expires"],0.)
