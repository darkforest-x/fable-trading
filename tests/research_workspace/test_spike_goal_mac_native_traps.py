import pytest

from yoyo.research_workspace.spike_goal import mac_native_traps as m


def row():
    at = m.o.millis("2026-12-17")
    return dict(t=at,msb=at,origin=at-2*m.o.QUARTER,plan_time=at-m.o.QUARTER,model="M2-D",arm="V3",
                side=-1,score=60,entry_time=at+m.o.FIVE,entry=99.,close=100.,reference=100.,stop=105.,
                target=90.,levels=[105.,90.,90.],symbol="A",event="a",expires=m.chain.WINDOWS["recent"][1])


def test_fresh_warning_only_then_delayed_quote():
    v = row()
    m.verify(v,"recent","Mac15/",.001)
    for bad in (dict(msb=v["origin"]),dict(entry_time=v["t"]),dict(target=98.),dict(side=1),dict(expires=v["t"])):
        with pytest.raises(AssertionError):
            m.verify(dict(v,**bad),"recent","Mac15/",.001)


def test_economic_duplicates_preserve_priority_without_losing_later_quotes():
    a = row()
    b,c = dict(a,event="b",score=70),dict(a,event="c",entry_time=a["entry_time"]+m.o.FIVE)
    keep,aliases,removed = m.distinct([a,b,c])
    assert keep==[b,c] and aliases=={"a":"b"} and removed==[]
    assert m.distinct([dict(a,levels=[105.,98.99999999,98.99999999])])[2]==["a"]


def test_normal_clocks_only():
    a = row()
    batch = [dict(period="recent",rows=[a])]
    r = m.collect([("Mac15/",None,batch),("Weekly/",0,batch),("Weekly/",1,batch),("",None,batch)],"recent",.001)
    assert [x["event"] for x in r["rows"]]==["Trap/Mac15/a"]
