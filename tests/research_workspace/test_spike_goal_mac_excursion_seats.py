from itertools import product
from math import prod

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_excursion_seats as m


def brute(jobs):
    best = 1.
    for choices in product(*[[None]+options for _,_,options in jobs]):
        for at in {t for t,_,_ in jobs}:
            live = [s for (i,s,_),v in zip(jobs,choices) if v and i<=at<v[0]]
            if len(live)>2 or len(live)!=len(set(live)):
                break
        else:
            best = max(best,prod(1+v[1] for v in choices if v))
    return best*1000


def test_two_seat_time_compression_matches_every_bar_including_ties_and_same_coin():
    jobs = [(0,"A",[(1,.03),(2,.07),(3,.08),(4,.11)]),(0,"B",[(1,.04),(2,.08),(3,.09)]),
            (2,"A",[(3,.13),(4,.3)]),(2,"C",[(3,.14),(4,.16)]),(3,"D",[(4,.25)])]
    sparse = [(t,s,[r for r in choices if r[0] in (2,3,4)]) for t,s,choices in jobs]
    assert m.bound(sparse)["ceiling"]==pytest.approx(brute(jobs))
    assert m.bound(jobs[::-1])["ceiling"]==pytest.approx(brute(jobs))
    assert m.bound(jobs)["ceiling"]<m.bound(jobs)["loose"]


@pytest.mark.parametrize("side",[1,-1])
def test_excursion_excludes_entry_and_future_receipt_from_earlier_release(side):
    def leg(k,j):
        return dict(key="x/"+str(k),j=j,gross=4.,net=3.8,funding=0.)
    t = dict(i=0,end_i=4,side=side,price=100.,symbol="X",last=4,risk=2.,legs=[leg(0,4),leg(1,4)])
    moves = np.array([70.,2.,3.,4.,8.])
    prices = np.full(5,100.)
    market = {"X":(prices,np.zeros(5))}
    extremes = {"X":(100+moves,100-moves)}
    options = m.opportunities(t,market,extremes,[0,2,4])
    assert [v[0] for v in options]==[2,4]
    assert [v[1] for v in options]==pytest.approx([.005*2.9,.005*7.9])
