from yoyo.research_workspace.spike_goal import mac_half_msb_capital as m


def test_strict_observer_requires_same_week_and_symbol_and_uses_first_visible_time():
    q = m.STEP
    v3 = dict(side=1,model="M2-A",event="V3/t",symbol="ETH",time=4*q+m.o.FIVE,
              draw=0,price=9,stop=8,targets=[11,13],end_i=90,score=60,i=25)
    v4 = dict(event="V4.2/e",symbol="ETH",end_i=90,time=3*q,msb=q,score=51)
    def linked(*rows):
        return m.links({r["event"]:r for r in rows},dict(tickets=[v3]))[0]
    assert linked(v4)=={"V3/t":"V4.2/e"}
    for change in (dict(symbol="BTC"),dict(time=4*q),dict(time=5*q),dict(end_i=120)):
        assert not linked(dict(v4,**change))
    late = dict(v4,event="late",time=4*q,score=90)
    early = dict(v4,event="early",time=2*q,score=90)
    assert linked(early,v4,late)==linked(v4)
    assert linked(v4,dict(v4,event="better",score=64))=={"V3/t":"better"}


def test_skip_short_random_and_wrong_confirmation_even_with_a_valid_watch():
    q = m.STEP
    watch = {"e":dict(event="e",symbol="ETH",end_i=90,time=2*q,score=70)}
    v3 = dict(side=1,model="M2-A",symbol="ETH",end_i=90,time=3*q+m.o.FIVE,draw=0)
    for change in (dict(side=-1),dict(model="M1-A"),dict(draw=1)):
        assert m.links(watch,dict(tickets=[dict(v3,**change)]))==({},{})
