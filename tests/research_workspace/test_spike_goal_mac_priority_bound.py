from itertools import permutations,product

import numpy as np

from yoyo.research_workspace.spike_goal import mac_priority_bound as m


def test_forced_orders_do_not_leave_a_slot_for_a_later_winner():
    ts = [dict(symbol=s,i=i,last=3) for i,s in enumerate("XYZ")]
    paths = [np.array([0.,0.,0.,-.02]),np.array([0.,0.,-.01]),np.array([0.,.2])]
    actual = m.solve(ts,paths,[np.full(len(p)-1,.5) for p in paths])
    assert actual["end"]==970. and actual["peak"]==1000. and not actual["relaxations"]


def test_signed_envelope_matches_exhaustive_orderings_including_shared_exits():
    ts = [dict(symbol=s,i=i,last=z) for s,i,z in
          [("A",0,2),("B",0,3),("A",0,3),("B",1,3),("C",1,4),("D",2,4),("A",2,3)]]
    random = np.random.default_rng(7341)
    paths = [np.r_[-.0005,random.uniform(-.03,.05,size=t["last"]-t["i"])] for t in ts]
    result = m.solve(ts,paths,[np.full(len(p)-1,.5) for p in paths])
    outcomes = []
    for orders in product(permutations([0,1,2]),permutations([3,4]),permutations([5,6])):
        values = {():{(1000.,):None}}
        high = 1000.
        for at,order in enumerate(orders):
            values = m.hull.settle(values,ts,paths,at)
            held, = values
            vec, = values[held]
            for j in order:
                if len(held)==2 or any(ts[h]["symbol"]==ts[j]["symbol"] for h in held):
                    continue
                base = vec[0]+sum(w*paths[h][at-ts[h]["i"]] for w,h in zip(vec[1:],held))
                held,vec = (*held,j),(*vec,base)
            values = {held:{vec:None}}
            for tick in range(at,at+1 if at<2 else 5):
                mark = vec[0]+sum(w*paths[h][min(tick,ts[h]["last"])-ts[h]["i"]] for w,h in zip(vec[1:],held))
                high = max(high,mark)
        outcomes.append((high,mark))
    assert not result["relaxations"]
    assert np.allclose([result["peak"],result["end"]],np.max(outcomes,axis=0))


def test_margin_uncertainty_is_relaxed_and_counted():
    tickets = [dict(symbol=s) for s in "XY"]
    states = {(0,):{(1000.,1000.):None}}
    result,n = m.force(states,tickets,[1],{0:[0.],1:[0.]},{0:2.9,1:.75})
    assert n==1 and (0,) in result
    assert set(result[0,1])=={(1000.,1000.,0.),(1000.,1000.,1000.)}
