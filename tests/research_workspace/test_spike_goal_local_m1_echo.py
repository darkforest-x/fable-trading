from yoyo.research_workspace.spike_goal import local_m1_echo as x


def row(name,bar,**changes):
    t = dict(event=name,draw=0,side=1,score=55,model="M1-C",symbol="X",i=bar,time=bar*x.o.FIVE,
             end_i=10,price=10.,stop=9.,targets=[12.,13.])
    return dict(t,**changes)


def test_same_quote_is_too_late_and_expiry_must_match():
    primary = row("V4.2-both/a",3)
    b = [row("V3/y",4),row("V3/x",3)]
    a = [primary,row("V4.2-both/b",4),row("V4.2-both/c",3,end_i=9),row("V3/q",3)]
    assert x.links(a,b)==({"V3/y":"V4.2-both/a"},{})
    assert x.links(a[:1],b)==x.links(a,b)


def test_earlier_paid_targets_are_not_required_to_link():
    a = [row("V4.2-both/a",1),row("V4.2-both/b",2,model="M1-A")]
    b = [row("V3/1",5),row("V3/2",6,model="M1-A")]
    assert x.links(a,b)[0]=={"V3/1":"V4.2-both/b","V3/2":"V4.2-both/b"}


def test_later_chart_close_has_no_effect_on_prior_native_exit():
    t = row("V3/order",1,last=2,end_i=4,net_r=-1.,
            legs=[dict(key="x/0",reason=1),dict(key="x/1",reason=1)])
    r = x.outcome(t,dict(upper=11.,quote=10.),{"X":([12.,10.,11.,14.,10.],[])},
                  [n*x.o.FIVE for n in range(5)])
    assert x.summarize([r])==dict(n=1,midpoint=0,high=0,waiting=1,break_by_exit=0,
                                  break_by_expiry=1,net_r=-1.)
