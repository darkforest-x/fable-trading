from itertools import product

import numpy as np

from yoyo.research_workspace.spike_goal import mac_day_direction as m


def test_envelope_matches_all_daily_direction_combinations_with_cross_day_carry():
    items = [dict(i=i,last=z,symbol=s,side=d) for i,z,s,d in [
        (0,7,"A",1),(0,4,"B",-1),(1,6,"C",-1),(1,4,"A",1),(2,7,"X",1),
        (3,4,"D",-1),(4,6,"B",1),(5,7,"C",-1),(6,8,"D",1)]]
    dates = {0:0,1:0,2:1,3:1,4:2,5:2,6:2}
    for seed in range(5):
        rng = np.random.default_rng(seed)
        paths = [np.r_[-.001,rng.uniform(-.1,.1,t["last"]-t["i"])] for t in items]
        sizes = [np.full(len(v)-1,.7) for v in paths]
        got = m.solve(items,paths,sizes,dates)
        assert got["two_sided_dates"]==3 and not got["relaxations"]
        all_routes = []
        for pattern in product(((),(-1,),(1,),(-1,1)),repeat=3):
            ids = [j for j,t in enumerate(items) if t["side"] in pattern[dates[t["i"]]]]
            all_routes.append(m.base.priority.solve(*[[a[j] for j in ids] for a in (items,paths,sizes)]))
        for key in ("peak","end"):
            assert np.isclose(got[key],max(z[key] for z in all_routes),rtol=1.e-12)


def test_live_pairs_keep_distinct_unrealized_bases_and_skip_only_sides_present():
    a,b = (1000.,1000.,950.),(980.,1001.,1000.)
    assert set(m.merge([{(0,1):{a:None}},{(0,1):{b:None}}])[(0,1)])=={a,b}
    assert len(list(m.routes([0],{0:[0,1]},[dict(side=-1),dict(side=-1)])))==2
    assert m.solve([],[],[],{})["end"]==1000.
