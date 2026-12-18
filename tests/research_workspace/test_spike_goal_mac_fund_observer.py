from yoyo.research_workspace.spike_goal import mac_fund_observer as study


def test_route_unlinked_observer_and_preserve_prior_control_for_exact_alias():
    t = dict(event="original",symbol="X",draw=0,i=1,time=300000,price=10,side=1,
             end_i=10,stop=9,targets=[11,12],score=60)
    source = dict(tickets=[dict(t,event="copy"),dict(t,event="copy",draw=1),
                           dict(t,event="fresh",symbol="Y")],alternative=[])
    base = dict(tickets=[t,dict(t,draw=1)],alternative=[])
    book,aliases,alone = study.routed(base,source,{"copy","fresh"})
    assert aliases=={"copy":"original"} and len(alone["tickets"])==3
    assert [t["event"] for t in book["tickets"]]==["original","original","fresh"]


def test_same_clock_retirement_does_not_block_confirmed_order():
    early = dict(event="early",model="M1-C",time=0,draw=0,symbol="X",last=1,price=5,
                 stop=4,targets=[6,7],net_r=2,legs=[])
    later = dict(early,event="Weekly/late",model="M2-A",i=1,time=300000)
    order = dict(event="Weekly/late",net=1,equity=1000)
    prior = dict(accepted=[order],skips=[])
    after = dict(accepted=[dict(order,event="early"),order],skips=[])
    record = study.outcomes(dict(tickets=[early,later]),prior,after,{"late":"early"},{},{},[0,300000])
    assert not record["late"]["occupied"] and record["late"]["late"]["net"]==1
