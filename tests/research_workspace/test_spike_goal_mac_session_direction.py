from datetime import datetime
from itertools import product

import numpy as np

from yoyo.research_workspace.spike_goal import mac_session_direction as m


def test_signal_not_quote_and_dst_folds_do_not_split_session():
    def key(utc):
        return m.session(int(datetime.fromisoformat(utc+"+00:00").timestamp()*1000))
    assert key("2026-06-02T12:00")==("2026-06-02",0)
    assert key("2026-06-02T12:05")==("2026-06-02",1)
    assert key("2026-06-02T04:00")==("2026-06-01",2)
    assert key("2026-03-08T06:55")==key("2026-03-08T07:15")
    assert key("2026-11-01T05:30")==key("2026-11-01T06:30")


def test_three_sessions_match_exhaustive_direction_sets_with_carry():
    items = [dict(i=i,last=last,symbol=symbol,side=side) for i,last,symbol,side in
             [(0,6,"x",1),(0,4,"y",-1),(1,3,"x",-1),(2,5,"z",-1),(4,6,"w",1),(4,8,"q",-1)]]
    blocks = {0:("d",0),1:("d",0),2:("d",1),4:("d",2)}
    rng = np.random.default_rng(34)
    paths = [np.r_[-.001,rng.uniform(-.10,.10,t["last"]-t["i"])] for t in items]
    sizes = [np.full(len(path)-1,.7) for path in paths]
    got = m.daily.solve(items,paths,sizes,blocks)
    assert got["days"]==3 and not got["relaxations"]
    exhaustive = []
    for mode in product(((),(1,),(-1,),(-1,1)),repeat=3):
        ids = [j for j,t in enumerate(items) if t["side"] in mode[blocks[t["i"]][1]]]
        exhaustive.append(m.base.priority.solve(*[[v[j] for j in ids] for v in (items,paths,sizes)]))
    for key in ("peak","end"):
        assert np.isclose(got[key],max(v[key] for v in exhaustive),rtol=1.e-12)
