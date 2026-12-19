from datetime import datetime
from itertools import combinations

import numpy as np

from yoyo.research_workspace.spike_goal import mac_day_bound as m


def test_local_midnight_attaches_to_signal_across_dst_transitions():
    for date,utc,prior in [("2026-03-09","04","2026-03-08"),("2026-11-02","05","2026-11-01")]:
        stamp = int(datetime.fromisoformat(f"{date}T{utc}:00:00+00:00").timestamp()*1000)
        assert m.date_of(stamp)==prior
        assert m.date_of(stamp+m.o.FIVE)==date


def test_signed_bound_matches_all_subsets_of_dates_with_positions_crossing_dates():
    items = [dict(i=i,last=z,symbol=s) for i,z,s in
             [(0,6,"X"),(0,3,"Y"),(0,2,"X"),(1,4,"Z"),(2,4,"Y"),(3,6,"Z"),(4,6,"Y"),(5,6,"A")]]
    dates = {0:1,1:1,2:2,3:3,4:4,5:4}
    for seed in range(5):
        rng = np.random.default_rng(seed)
        paths = [np.r_[-.0005,rng.uniform(-.08,.05,t["last"]-t["i"])] for t in items]
        sizes = [np.full(len(x)-1,.5) for x in paths]
        got = m.solve(items,paths,sizes,dates)
        assert got["days"]==4 and not got["relaxations"]
        results = [dict(end=1000.,peak=1000.)]
        for n in range(1,5):
            for enabled in combinations(range(1,5),n):
                chosen = [i for i,t in enumerate(items) if dates[t["i"]] in enabled]
                results.append(m.priority.solve(*[[xs[j] for j in chosen] for xs in (items,paths,sizes)]))
        for k in ("end","peak"):
            assert np.isclose(got[k],max(r[k] for r in results))


def test_quiet_day_cannot_erase_earlier_loss_or_free_its_symbol():
    tickets = [dict(i=0,last=3,symbol="Z"),dict(i=1,last=2,symbol="Z")]
    paths = [np.array([0.,.4,.1,-.1]),np.array([0.,.2])]
    out = m.solve(tickets,paths,[np.ones(3)*.2,np.array([.2])],{0:1,1:2})
    assert out["peak"]==1400. and out["end"]==1200.
