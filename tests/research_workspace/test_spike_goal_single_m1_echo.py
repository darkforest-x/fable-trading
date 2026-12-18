from yoyo.research_workspace.spike_goal import single_m1_echo as x


def test_distinct_observer_streams_have_independent_predecessors():
    fields = dict(model="M1-C",side=1,symbol="X",score=55,draw=0,i=4,end_i=9,price=10.,
                  stop=9.,targets=[11.,12.])
    single = dict(fields,event="V4.2/a",time=x.o.FIVE)
    dual = dict(fields,event="V4.2-both/b",time=x.o.FIVE*2)
    later = dict(fields,event="V3/x",time=x.o.FIVE*4)
    assert x.echo.links([single,dual],[later])[0]=={"V3/x":"V4.2-both/b"}
    assert x.echo.links([single,dual],[later],arm=x.single.SINGLE)[0]=={"V3/x":"V4.2/a"}


def test_same_bar_signal_cannot_use_a_future_quote():
    common = dict(model="M1-C",side=1,symbol="ETH-USDT-SWAP",score=45,draw=0,i=1,end_i=3,
                  time=x.o.FIVE,price=11.,stop=9.,targets=[12.,14.])
    assert x.echo.links([dict(common,event="V4.2/a")],[dict(common,event="V3/x")],arm="V4.2")==({},{})
