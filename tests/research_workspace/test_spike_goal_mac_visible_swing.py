import numpy as np

from yoyo.research_workspace.spike_goal import mac_visible_swing as m


def test_order_matters_even_when_max_and_min_are_identical(tmp_path):
    samples = []
    for side,target in [(1,120.),(-1,83.)]:
        for head in ([90.,110.],[110.,90.]):
            samples.append(dict(side=side,target=target,closes=list(head)+[100.]*287))
    expected = [True,False,False,True]
    assert [m.witness(s)["keep"] for s in samples]==expected
    assert m.day.pace.native.invoke(m.build(tmp_path),samples)==expected


def test_next_quote_cannot_supply_the_observed_swing():
    grid = np.arange(290)*m.o.FIVE
    prices = np.full(290,100.)
    t = dict(symbol="A",side=1,time=grid[289],i=289)
    row = dict(symbol="A",side=1,t=grid[288],target=101.,close=100.)
    prices[-1] = 150.
    q = m.probe(row,t,{"A":(prices,)},grid)
    assert max(q["closes"])==100. and not m.witness(q)["keep"]
