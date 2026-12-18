import pytest

from yoyo.research_workspace.spike_goal import after_mid as w


def test_payment_on_signal_bar_is_visible_but_payment_on_quote_bar_is_not():
    q = w.o.FIVE
    grid = [i*q for i in range(10)]
    a = dict(event="a",draw=0,time=q,side=1,model="M1-C",targets=[11.,12.],
             legs=[dict(reason=4,j=4,exit_time=4*q-1,exit_price=11.,key="a/0/0"),
                   dict(reason=1,j=8,exit_time=8*q,exit_price=9.,key="a/0/1")])
    b = dict(event="b",draw=0,time=5*q,i=5)
    assert w.release(a,4*q,grid)==4*q and w.release(a,3*q,grid) is None
    assert w.release(dict(a,legs=a["legs"][:1]),4*q,grid)==4*q
    alt = dict(a,legs=[dict(a["legs"][0],reason=1)])
    book = dict(tickets=[a],alternative=[alt])
    chosen,ev = w.filter_paid(book,dict(tickets=[b]),{"b":"a"},grid)
    assert chosen=={"b":"a"} and ev["b"]["ambiguous"]
    assert w.filter_paid(book,dict(tickets=[dict(b,time=4*q,i=4)]),{"b":"a"},grid)[0]=={}
    with pytest.raises(AssertionError):
        w.release(dict(a,targets=[10.,12.]),4*q,grid)
