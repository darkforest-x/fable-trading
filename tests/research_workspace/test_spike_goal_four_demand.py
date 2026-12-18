from yoyo.research_workspace.spike_goal import four_demand as d

Q = d.o.QUARTER
ROW = dict(event="x",model="M4-A",t=Q,msb=Q,expires=20*Q,side=1,stop=89.,target=120.,
           close=111.,score=60,plan_time=0)
ZONE = (90.,100.,110.)


def bar(i,low,price,op=100.,high=115.):
    return dict(end=i*Q,l=low,h=high,c=price,o=op)


def test_native_probe_is_observational():
    source = d.h.source()
    changed = d.instrument(source)
    assert source.count("Engine.compute")==changed.count("Engine.compute")
    assert 'row["demand"]' in changed and "msg.queries[sym]" in changed


def test_seed_is_known_before_next_price():
    assert d.seed(ROW,0.001)
    assert d.seed(dict(ROW,skip="next_quote/insufficient_room"),0.001)
    assert not d.seed(dict(ROW,msb=0),0.001)
    assert not d.seed(dict(ROW,skip="repeat"),0.001)


def test_demand_retest_and_first_strict_green_reclaim():
    bars = [bar(2,101.,110.,102.),bar(3,100.,105.,106.),bar(4,99.,100.,99.),bar(5,99.,101.)]
    assert d.decision(ROW,ZONE,bars[:3])["status"]=="expired"
    r = d.decision(ROW,ZONE,bars+[bar(6,80.,90.)])
    assert r["status"]=="review" and r["at"]==5*Q and r["touch"]==3*Q
    assert d.decision(ROW,ZONE,[bar(2,100.,104.)])["status"]=="review"


def test_demand_cancellation_precedes_reclaim():
    assert d.decision(ROW,ZONE,[bar(2,90.,105.)])["reason"]=="structure lost"
    assert d.decision(ROW,ZONE,[bar(2,99.,105.,high=120.)])["reason"]=="target before entry"
    assert d.decision(ROW,ZONE,[bar(2,90.,105.,high=120.)])["reason"]=="structure lost"


def test_replacement_retains_other_controls_and_drops_old_alternatives():
    from yoyo.research_workspace.spike_goal import four_demand_capital as a
    one = dict(model="M1-A",event="a",draw=2)
    old = dict(model="M4-A",event="b",draw=0,time=1)
    new = dict(old,time=2)
    merged = a.replace(dict(tickets=[one,old],alternative=[old],instruments={}),
                       dict(tickets=[new],alternative=[],instruments={}))
    assert merged["tickets"]==[one,new] and not merged["alternative"]
