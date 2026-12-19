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


def test_preserve_entire_same_window_cohort_before_rolling_reuse():
    from yoyo.research_workspace.spike_goal import mac_native_traps_capital as cap
    t = dict(symbol="A",time=1,end_i=5,side=-1,price=99,stop=105,targets=[90,90],event="old",
             score=40,model="M2-D",draw=0,legs=[dict(key="old/0/1")])
    b = dict(instruments={},tickets=[dict(t,draw=d) for d in range(3)],alternative=[t])
    def shared(symbol,digest,parents,offset):
        assert list(parents)==["b"]
        return [parents["b"]],[]
    take = cap.copier([b],shared)
    actual,alt = take("A","digest",dict(a=dict(t,event="new"),b=dict(t,event="b",time=3)),0)
    assert [(v["event"],v["draw"]) for v in actual]==[("new",0),("new",1),("new",2),("b",0)]
    assert alt[0]["legs"][0]["key"]=="new/0/1"


def test_original_copy_and_controls_survive_duplicate_warning():
    from yoyo.research_workspace.spike_goal import mac_native_traps_capital as cap
    t = dict(symbol="A",time=1,end_i=5,side=-1,price=99,stop=105,targets=[90,90],event="prior",draw=0)
    new = [dict(t,draw=d,event="warning") for d in range(3)]
    assert cap.chain.rc.distinct([t],new)==([],{"warning":"prior"})
