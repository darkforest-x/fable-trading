from itertools import product

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import bound as b


def ticket(s, i, j, gross):
    leg = dict(j=j, gross=gross, fees=.02, friction=.01, funding=-.01, net=gross-.02)
    return dict(symbol=s, event=s+str(i), i=i, score=50, last=j, legs=[leg,leg], price=100.,
                risk=2., net_r=leg["net"], model="M1-C", side=1)


def test_all_subsets_with_interim_marks_same_clock_and_busy_assets():
    market = {s:(np.array([100.,100.,125. if s == "B" else 100.,100.,100.,100.]),
                 np.array([0.,0.,-.0001,0.,0.,0.])) for s in "ABCD"}
    ticks = np.arange(6)
    all_tickets = [ticket("A",1,2,-1), ticket("B",1,4,-1), ticket("C",2,5,2),
                   ticket("D",2,4,1), ticket("C",3,5,1), ticket("A",4,5,2)]
    bound = b.envelope(all_tickets,market,ticks)
    limits = {x["event"]:x["entry_cap"] for x in bound["rows"]}
    assert limits["C2"] > 1100
    for pick in product((True,False), repeat=len(all_tickets)):
        sub = [t for t,yes in zip(all_tickets,pick) if yes]
        a = b.c.allocate(sub, market, ticks)
        assert a["end"] <= bound["upper_usdt"]
        assert all(row["equity"] <= limits[row["event"]] for row in a["accepted"])


def test_sequential_bound_drops_only_losing_contributions():
    ticks = np.arange(5)
    market = {"A":(np.full(5,100.), np.zeros(5))}
    events = [ticket("A",0,1,1),ticket("A",1,2,-1),ticket("A",2,4,2)]
    u = b.envelope(events,market,ticks)
    best = b.c.allocate(events[::2], market,ticks)
    assert u["upper_usdt"] == pytest.approx(best["end"], abs=1e-7)


def test_archived_bound_and_denominators():
    data = b.p.archive(b.p.ROOT / "exp-spike-m1m4-okx26-filter-bound-20261219-v1/okx26-bound.json.gz",
                       "a47f8ee0ec1b845ce439d8107c6c370c4a6e9986b1a7f9171cac122bc965131b")
    for name, count, max_usdt in (("primary", 200, 1776.532273), ("preceding", 241, 2179.589873)):
        s = data["periods"][name]
        assert s["all"]["count"] == count
        assert s["all"]["upper_usdt"] == pytest.approx(max_usdt, abs=1e-5)
        for v in s.values():
            assert v["actual"] < v["upper_usdt"] < 100000
            total = 1000 + sum(r["entry_cap"]*(max(0,r["end_fraction"])+1e-12) for r in v["rows"])
            assert total == pytest.approx(v["upper_usdt"], abs=1e-7)
