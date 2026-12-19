import pytest

from yoyo.research_workspace.spike_goal import mac_origin_pullback as x


@pytest.mark.parametrize("side",[-1,1])
def test_only_signal_side_matters(side):
    q = dict(side=side,average=100,close=100-side)
    assert x.rule(q) and x.rule(dict(q,exit=0,entry=9999))
    assert not x.rule(dict(q,close=100+side))
    assert not x.rule(dict(q,close=100))
    assert not x.rule(dict(q,average=None))


def test_receipt_attribution_never_counts_an_unfunded_winner():
    tickets = [dict(event="a",side=-1,price=100,risk=5,targets=[90,80],net_r=-1.),dict(event="b",net_r=10.)]
    stats = x.describe(tickets,dict(trades=1,accepted=[dict(event="a",net=-10)],components=dict(net=-10)))
    assert stats["paid_r"]==-1 and stats["profits"]==0 and stats["losses"]==-10
    assert stats["full_plan_r"]==pytest.approx((15-.1-.017)/5)
