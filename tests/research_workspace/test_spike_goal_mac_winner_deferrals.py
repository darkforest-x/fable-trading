from itertools import permutations, product

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_winner_deferrals as m


def brute(rows,marks):
    """Enumerate admissible ordered subsets of tiny artificial interval sets."""
    starts = sorted(set(t["i"] for t in rows))
    end,peak = np.zeros((2,len(starts)+1))
    batches = [[j for j,t in enumerate(rows) if t["i"]==at] for at in starts]
    choices = [[s for n in range(min(2,len(q))+1) for s in permutations(q,n)] for q in batches]
    for schedule in product(*choices):
        admitted = {}
        def value(at):
            return m.c.CAPITAL+sum(basis*marks[h][min(at,rows[h]["last"])-rows[h]["i"]]
                                   for h,basis in admitted.items() if rows[h]["i"]<=at)
        count = 0
        for at,batch,selected in zip(starts,batches,schedule):
            live = [rows[h]["symbol"] for h in admitted if rows[h]["last"]>at]
            active = live+[rows[j]["symbol"] for j in selected]
            if len(active)>2 or len(set(active))!=len(active):
                break
            if len(active)<2 and any(rows[j]["symbol"] not in active for j in batch):
                count += 1
            for j in selected:
                admitted[j] = value(at)
        else:
            stamps = sorted({t["i"]+i for t in rows for i in range(t["last"]-t["i"]+1)})
            end[count:] = np.maximum(end[count:],value(stamps[-1]))
            peak[count:] = np.maximum(peak[count:],max(map(value,stamps)))
    return end,peak


def test_independent_envelopes_dominate_ordered_subsets_including_shared_releases():
    rng = np.random.default_rng(117)
    for _ in range(20):
        rows,marks = [],[]
        for i in [0,0,1,2,2,3]:
            length = int(rng.integers(1,5))
            rows.append(dict(i=i,last=i+length,symbol=rng.choice(["A","B","C"])))
            path = rng.uniform(-.04,.13,size=length+1)
            path[0],path[-1] = -.001,rng.uniform(.001,.08)
            marks.append(path)
        exact = brute(rows,marks)
        actual = m.bounds(rows,marks,4)
        for a,b in zip(actual,exact):
            assert (a+1e-7>=b).all()


def test_many_simultaneous_refusals_cost_one_clock_and_no_cost_for_same_symbol():
    rows = [dict(i=0,last=2,symbol=s) for s in "ABC"]+[dict(i=1,last=2,symbol="A")]
    marks = [np.array([0.,0.,.01])]*3+[np.array([0.,.10])]
    end,_ = m.bounds(rows,marks,2)
    assert end==pytest.approx([1020.,1110.,1110.])
    rows = [dict(i=0,last=2,symbol="X"),dict(i=1,last=2,symbol="X"),dict(i=2,last=3,symbol="X")]
    end,_ = m.bounds(rows,marks[:1]+marks[3:]*2,3)
    assert end==pytest.approx([1111.,1210.,1210.,1210.])


def test_deferred_pair_release_does_not_force_an_extra_deferral():
    rows = [dict(i=0,last=3,symbol="A"),dict(i=0,last=2,symbol="B"),
            dict(i=1,last=2,symbol="C"),dict(i=2,last=3,symbol="B")]
    marks = list(map(np.array,([0.,0.,.25,.01],[0.,0.,.1],[0.,.01],[0.,.2])))
    end,peak = m.bounds(rows,marks,0)
    assert end[0]==pytest.approx(1000.+100.+10.+.2*1350.)
    assert peak[0]>=end[0]


def test_missing_threshold_is_not_zero():
    assert m.certificate(np.array([1000.]))["minimum"] is None
    assert m.certificate(np.array([50000.,100001.]))["minimum"]==1
    assert m.certificate(np.array([110000.]))["previous"] is None
