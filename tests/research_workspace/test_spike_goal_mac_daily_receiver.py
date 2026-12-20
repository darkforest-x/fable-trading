import pytest

from yoyo.research_workspace.spike_goal import mac_daily_receiver as m


def data():
    keys = ["V3/a","D1Watch/M5/V3/b","V3/c","V3/d","V3/e","V3/f"]
    watches = {k:dict(symbol="S",signal=10,day=0,modes=["V4.2"]) for k in keys}
    rows = {k:dict(symbol="S",side=1,signal=10,settlement=8 if r is not None else 0,rate=r,
                   keep=r is not None and r>0) for k,r in zip(keys,[-.1,-.1,.1,None,0.,-.1])}
    return watches,rows,{k:dict(allowed=k!="V3/f") for k in keys}


def test_only_known_receivers_from_either_source_can_receive_cash():
    assert m.exceptions(*data())=={"V3/a","D1Watch/M5/V3/b"}


@pytest.mark.parametrize("field,value",[("side",-1),("settlement",10),("settlement",11),
                                        ("rate",float("nan")),("symbol","T")])
def test_clock_or_symbol_mismatch_fails(field,value):
    w,r,d = data()
    r["V3/a"][field] = value
    with pytest.raises(AssertionError):
        m.exceptions(w,r,d)


def test_same_close_does_not_start_a_new_watch():
    at = 2*m.p.DAY
    row = dict(event="V3/a",symbol="S",i=1,time=at+m.o.FIVE,side=1,draw=0,model="M2-A")
    box = dict(key="S",origin=0,ready=1)
    lookup = {("S",at):{"V4.2":box}}
    assert not m.watch.qualify([row],lookup,[at])
    lookup["S",at-m.p.DAY] = {"V4.2":box}
    assert set(m.watch.qualify([row],lookup,[at]))=={"V3/a"}


def test_virtual_conversion_does_not_refill_or_displace():
    before = dict(accepted=[dict(event="a")],virtual=["b","c"])
    after = dict(accepted=[dict(event="a"),dict(event="b")],virtual=["c"])
    assert m.unchanged(before,after,{"b","d"})=={"b"}
    after["accepted"][0] = dict(event="d")
    with pytest.raises(AssertionError):
        m.unchanged(before,after,{"b","d"})
