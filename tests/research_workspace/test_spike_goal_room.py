"""Validate the ex-post upper inequality independently of strategy accounting."""
from itertools import product

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import room as r


def test_path_does_not_get_the_quote_bar_or_late_prices():
    prices = np.array([[100.,999.,1.,100.], [100.,102.,90.,101.], [101.,112.,99.,105.], [105.,200.,1.,5.]])
    rates = np.array([1.,.03,-.02,1.])
    long = r.room(prices,rates,0,2,1)
    short = r.room(prices,rates,0,2,-1)
    assert long == pytest.approx([1+.75*.02,1+.75*(12+.02*105)/100])
    assert short == pytest.approx([1+.75*(10+.03*101)/100]*2)


def test_exact_two_slot_recurrence_with_ties_and_expiry():
    rng = np.random.default_rng(19)
    for n in (1,3,6,8):
        starts = np.sort(rng.integers(0,6,n))
        events = [dict(i=t,key=str(i),factors=np.sort(1+rng.random(4))) for i,t in enumerate(starts)]
        best = 1.
        for choices in product((0,1,2),repeat=n):
            value = 1.
            for slot in (1,2):
                ids = [i for i,j in enumerate(choices) if j==slot]
                for prev, nxt in zip(ids,ids[1:]+[None]):
                    span = 4 if nxt is None else min(4,starts[nxt]-starts[prev])
                    value *= events[prev]["factors"][span-1] if span else 0.
            best = max(best,value)
        assert r.evaluate(events)["two_slot"] == pytest.approx(best)
    assert r.evaluate([])["two_slot"] == 1.


def test_idle_slots_cannot_stack_three_simultaneous_entries():
    a = [dict(i=0,key=str(j),factors=np.array([j])) for j in (1.2,1.1,1.4)]
    assert r.evaluate(a)["two_slot"] == pytest.approx(1.2*1.4)
