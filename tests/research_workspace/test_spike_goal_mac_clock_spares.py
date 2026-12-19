from itertools import combinations

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_clock_spares as m


def ticket(k,s,i,z,value):
    leg = dict(j=z,gross=value,net=value,fees=0.,friction=0.,funding=0.)
    return dict(event=k,symbol=s,i=i,last=z,price=100.,risk=2.,side=1,score=1,end_i=10,
                model="M1-C",legs=[leg,leg],net_r=value)


def test_virtual_interval_blocks_late_and_same_coin_but_releases_on_time():
    core = [ticket("fund","A",1,5,-1.),ticket("shadow","B",4,7,99.)]
    optional = [ticket("late","C",3,5,10.),ticket("same","B",5,6,1.),
                ticket("free","C",1,4,2.),ticket("again","B",7,8,1.)]
    got = m.compatible(core+optional,{"fund","shadow"})
    assert [t["event"] for t in got]==["fund","shadow","free","again"]
    assert not any(np.any(v) for v in m.contribution(core[1],{"shadow"},None,None))


def test_signed_bound_matches_all_subsets_with_an_unfunded_hold():
    grid = np.arange(11)
    market = {s:(np.full(11,100.),np.zeros(11)) for s in "ABCD"}
    core = [ticket("fund","A",2,5,-1.),ticket("shadow","B",4,7,99.)]
    options = [ticket("conflict","C",1,5,10.),ticket("same","B",5,6,12.),
               ticket("early","C",1,4,1.),ticket("free","D",3,4,2.),
               ticket("late","A",5,8,2.),ticket("again","B",7,8,1.)]
    results = []
    for n in range(len(options)+1):
        for subset in combinations(options,n):
            if not m.c.allocate(core+list(subset),market,grid)["skips"]:
                results.append(m.c.allocate([core[0],*subset],market,grid,sample_at=slice(None)))
    chosen,v = m.envelope(core+options,{"fund","shadow"},{"shadow"},market,grid,True)
    assert {t["event"] for t in chosen}=={"fund","shadow","free","late","again"}
    assert v["fixed"]==pytest.approx(990.)
    assert v["terminal"]==pytest.approx(max(r["end"] for r in results))
    assert v["peak_upper"]>=max(r["sampled_equity"].max() for r in results)


def test_conflicting_required_slots_must_fail_closed():
    with pytest.raises(AssertionError):
        m.compatible([ticket("x","A",1,4,1.),ticket("y","A",2,5,1.)],{"x","y"})
