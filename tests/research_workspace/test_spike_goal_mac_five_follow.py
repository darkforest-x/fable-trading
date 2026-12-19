from types import SimpleNamespace

import pytest

from yoyo.research_workspace.spike_goal import mac_five_follow as m


def test_first_visibility_is_rounded_up_to_desk_clock_with_week_end_cutoff():
    def signal(i):
        return dict(t=i*m.o.FIVE,arm="V4.2",model="M3-B",skip="no_plan",msb=m.o.FIVE,
                    origin=0,event=str(i),expires=9*m.o.FIVE)
    batch = dict(period="recent",week="week",cutoff=6*m.o.FIVE,until=8*m.o.FIVE,
                 rows=[signal(i) for i in range(1,9)]+[dict(signal(1),skip="repeat")])
    packets,expired = m.align([batch])
    assert [t["t"]//m.o.FIVE for t in packets[0]["rows"]]==[3,3,3,6,6,6]
    assert expired=={"recent":["7","8"]}
    assert batch["rows"][0]["t"]==m.o.FIVE


def test_origin_and_break_are_known_at_first_visibility(monkeypatch):
    at = 12*m.o.FIVE
    raw = [(i*m.o.FIVE,10,11,8,10,1) for i in range(12)]
    h = [dict(t=0,end=at,h=10,l=7)]
    monkeypatch.setattr(m.cloud,"clipped",lambda f,s,t:(None,h,[]))
    row = dict(event="V4.2/A/0.0/0.0/M3-A/0",arm="V4.2",origin=0,visible=at-m.o.FIVE,
               t=at,side=1,score=60,model="M3-A",msb=at-m.o.FIVE,symbol="A",
               skip="no_plan",close=11,recovery=False)
    feed = SimpleNamespace(origin_five=raw)
    raw[10]=(10*m.o.FIVE,10,11,8,11,1)
    with pytest.raises(AssertionError):
        m.context(row,0,feed)
    h[0]["end"] = 0
    _,e = m.context(row,0,feed)
    assert e["origin"]==8 and e["msb"]==10
    with pytest.raises(AssertionError):
        m.context(dict(row,origin=at-m.o.FIVE),0,feed)


def test_m5_reaggregation_rejects_mismatched_high():
    q = dict(t=0,o=1,h=4,l=.5,c=3)
    rows = [(i*m.o.FIVE,1,4,.5,3,20) for i in range(3)]
    m.verify(rows,[q],0)
    with pytest.raises(AssertionError):
        m.verify(rows,[dict(q,h=5)],0)
