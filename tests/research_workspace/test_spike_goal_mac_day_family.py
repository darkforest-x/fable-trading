from itertools import product

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_day_family as m


def test_flavors_share_one_switch_and_no_order_is_invented():
    items = [dict(model=k) for k in ("M1-A","M1-D","M4-A","M2-A")]
    menus = list(m.routes([0,1],{0:[0,2],1:[1,3]},items))
    assert len(menus)==8
    assert all((0 in a.get(0,[]))==(1 in a.get(1,[])) for a in menus)
    assert menus[0]=={} and menus[-1]=={0:[0,2],1:[1,3]}
    assert m.solve([],[],[],{})["end"]==1000.
    with pytest.raises(AssertionError):
        m.family(dict(model="M7-A"))


def test_exhaustive_daily_subsets_with_carry_and_occupied_coins():
    items = [dict(i=i,last=z,symbol=s,model=f) for i,z,s,f in [
        (0,7,"A","M1-A"),(0,3,"B","M4-A"),(1,6,"C","M1-B"),(1,4,"A","M2-A"),
        (2,7,"X","M2-A"),(3,4,"D","M1-C"),(4,6,"B","M4-A"),(5,7,"C","M1-D")]]
    dates = {0:0,1:0,2:1,3:1,4:1,5:1}
    for seed in range(3):
        rng = np.random.default_rng(seed)
        paths = [np.r_[-.001,rng.uniform(-.1,.1,t["last"]-t["i"])] for t in items]
        sizes = [np.full(len(v)-1,.7) for v in paths]
        got = m.solve(items,paths,sizes,dates)
        assert got["families_per_day"]=={3:2} and got["relaxations"]==0
        values = []
        for bits in product((False,True),repeat=6):
            enabled = dict(zip(product((0,1),("M1","M2","M4")),bits))
            ids = [j for j,t in enumerate(items) if enabled[dates[t["i"]],t["model"][:2]]]
            values.append(m.old.base.priority.solve(*[[a[j] for j in ids] for a in (items,paths,sizes)]))
        for k in ("peak","end"):
            assert np.isclose(got[k],max(a[k] for a in values),rtol=1.e-12)
