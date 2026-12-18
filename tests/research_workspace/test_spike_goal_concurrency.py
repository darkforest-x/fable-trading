from itertools import combinations

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import concurrency as q


def test_coincident_options_allow_different_winners_at_each_mark():
    symbols = ["A", "A", "B", "C"]
    growth = np.array([[3., -1.], [4., 1.], [-2., 5.], [1., 4.]])
    loose, capped = q.positive(symbols, growth)
    assert loose == pytest.approx([8., 10.])
    assert capped == pytest.approx([5., 9.])


def test_envelope_dominates_every_subset_with_occupied_slots():
    times = np.arange(7)
    market = {s:(np.array([100.,100.,105.,100.,106.,103.,100.]), np.zeros(7))
              for s in "ABC"}
    tickets = []
    for n, (i, s, net) in enumerate([(0,"A",1), (0,"A",2), (0,"B",1), (0,"C",3),
                                      (2,"A",-2), (2,"B",2), (3,"C",1)]):
        leg = dict(j=i+3, gross=net, net=net, fees=0., friction=0., funding=0.)
        tickets.append(dict(i=i, symbol=s, event=str(n), price=100. if i != 2 else 105., score=10, risk=3.,
                            last=i+3, legs=[leg, leg], side=1, model="M1-A", net_r=net))
    bounds = q.ceilings(tickets, market, times)
    assert bounds["upper"] < bounds["prior"] and bounds["multiplicity"] == 2
    for n in range(len(tickets)+1):
        for subset in combinations(tickets, n):
            assert q.c.allocate(subset, market, times)["end"] <= bounds["upper"]
    assert q.ceilings([], market, times)["upper"] == 1000.
